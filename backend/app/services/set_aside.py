"""
Rules for an account that holds money put aside for one purpose, such as helping people:
  - the regular transfer into it is spending, once, under the type "Set aside"
  - what it pays out keeps its category, but is not spending again
  - money borrowed from it for a while, and put back, is neither
Everything below is worked out from the entries, so correcting one corrects the figures.
"""
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.categorizer.money_movement import CASH, NON_SPEND_CATEGORIES, SELF_TRANSFER, SET_ASIDE
from app.models.pot import PotAccount, PotChange
from app.models.transaction import Transaction
from app.parser.normalizer import is_self_account_transfer
from app.services.spend import ist_date

KIND = "set_aside"
RULE = "account_rule"
_UNSORTED = (None, "Uncategorized")
_WINDOW = timedelta(days=3)
# Money that left for something else and is expected back. Cash is taken as given away
_BORROWED = {c for c in NON_SPEND_CATEGORIES if c != CASH} | {"Repayments", "Repayment", SET_ASIDE}


def _live(db: Session):
    return db.query(Transaction).filter(Transaction.status != "ignored")


def _nameless(txn: Transaction) -> bool:
    return (txn.merchant_clean or "").strip().lower() in ("", "transaction")


def _is_mine(pot: PotAccount, txn: Transaction) -> bool:
    """A deposit from the user, not from someone else."""
    return (txn.category == SELF_TRANSFER or is_self_account_transfer(txn.merchant_clean)
            or (txn.category in _UNSORTED and _nameless(txn) and txn.amount_paise == pot.monthly_paise))


def _members(db: Session, pot: PotAccount) -> List[Transaction]:
    return _live(db).filter(Transaction.fund_id == pot.id).order_by(
        Transaction.transacted_at_utc, Transaction.id).all()


def _pairs(db: Session, pot: PotAccount) -> Dict[int, Transaction]:
    """The user's own deposits, by id, with the same money leaving their other account."""
    elsewhere = {c.txn_id for c in db.query(PotChange).filter(PotChange.pot_id != pot.id)}
    out = [t for t in _live(db).filter(
        Transaction.transaction_type == "debit", Transaction.fund_id.is_(None),
        or_(Transaction.category.is_(None), Transaction.category.in_(["Uncategorized", SELF_TRANSFER, SET_ASIDE])))
        # An unsorted payment that names someone went to them, not here
        if t.id not in elsewhere and (t.category in (SELF_TRANSFER, SET_ASIDE) or _nameless(t))]
    pairs, taken = {}, set()
    for deposit in _members(db, pot):
        if deposit.transaction_type != "credit" or not _is_mine(pot, deposit):
            continue
        near = [t for t in out if t.id not in taken and t.amount_paise == deposit.amount_paise
                and abs(t.transacted_at_utc - deposit.transacted_at_utc) <= _WINDOW]
        if near:
            pairs[deposit.id] = min(near, key=lambda t: abs(t.transacted_at_utc - deposit.transacted_at_utc))
            taken.add(pairs[deposit.id].id)
    return pairs


def _set_aside(db: Session, pot: PotAccount, pairs: Dict[int, Transaction]) -> List[Transaction]:
    """Payments marked Set aside that went into this account, whether or not their arrival was seen."""
    pots = db.query(PotAccount).filter(PotAccount.kind == KIND).all()
    paired = {t.id for t in pairs.values()}
    seen_elsewhere = {t.id for other in pots if other.id != pot.id for t in _pairs(db, other).values()}

    def here(txn: Transaction) -> bool:
        if txn.id in paired:
            return True
        if txn.id in seen_elsewhere:
            return False
        fits = [p.id for p in pots if p.monthly_paise == txn.amount_paise]
        return fits == [pot.id] or (not fits and len(pots) == 1)

    return [t for t in _live(db).filter(Transaction.transaction_type == "debit", Transaction.category == SET_ASIDE,
                                        Transaction.fund_id.is_(None)) if here(t)]


def _month(txn: Transaction) -> str:
    return ist_date(txn).strftime("%Y-%m")


def apply(db: Session, pot: PotAccount) -> int:
    """Finds the account's new entries and marks the regular transfer. Returns how many changed."""
    changed = 0
    # Banks sign their messages differently (SBI, SBIUPI, ...) for one account
    for txn in _live(db).filter(Transaction.card_last4 == pot.card_last4, Transaction.fund_id.is_(None),
                                Transaction.issuer.startswith(pot.issuer, autoescape=True)):
        txn.fund_id = pot.id
        changed += 1
    db.flush()

    pairs = _pairs(db, pot)
    months = {_month(t) for t in _set_aside(db, pot, pairs)}
    done = {c.txn_id for c in db.query(PotChange).filter(PotChange.pot_id == pot.id)}
    for deposit in _members(db, pot):
        sent = pairs.get(deposit.id)
        if not sent or sent.amount_paise != pot.monthly_paise or sent.category == SET_ASIDE:
            continue
        # A second one in a month is money being put back; a choice made since then is the user's
        chosen = (sent.review_source not in (None, "auto") and sent.reviewed_at_utc
                  and sent.reviewed_at_utc > pot.created_at_utc)
        if _month(sent) in months or sent.id in done or chosen:
            continue
        for txn, role, category in ((sent, KIND, SET_ASIDE), (deposit, "own_deposit", SELF_TRANSFER)):
            if txn.category == category:
                continue
            db.add(PotChange(pot_id=pot.id, txn_id=txn.id, role=role,
                             pair_txn_id=deposit.id if txn is sent else None,
                             prev_category=txn.category, prev_needs_review=txn.needs_review,
                             prev_review_source=txn.review_source or "auto"))
            txn.category, txn.needs_review, txn.review_source = category, False, RULE
            changed += 1
        months.add(_month(sent))
    db.flush()
    return changed


def is_borrowed(txn: Transaction) -> bool:
    return txn.category in _BORROWED


def looks_regular(db: Session, txn: Transaction) -> bool:
    """An unnamed payment of the monthly amount, in a month that has none set aside yet."""
    if txn.transaction_type != "debit" or txn.fund_id or not _nameless(txn) or txn.category not in _UNSORTED:
        return False
    return any(_month(txn) not in {_month(t) for t in _set_aside(db, pot, _pairs(db, pot))}
               for pot in db.query(PotAccount).filter(PotAccount.kind == KIND,
                                                      PotAccount.monthly_paise == txn.amount_paise))


def _expected(pot: PotAccount, members, pairs, given, until: Optional[datetime] = None) -> Optional[int]:
    """What the bank should hold, worked out from the last balance entered."""
    if pot.balance_paise is None:
        return None
    arrived = {t.id for t in pairs.values()}
    after = lambda t: t.transacted_at_utc > pot.balance_at_utc and (until is None or t.transacted_at_utc <= until)
    return (pot.balance_paise
            + sum(t.amount_paise if t.transaction_type == "credit" else -t.amount_paise for t in members if after(t))
            # sent, and not seen arriving yet
            + sum(t.amount_paise for t in given if t.id not in arrived and after(t)))


def difference(db: Session, pot: PotAccount, balance_paise: int, at: datetime) -> Optional[int]:
    """How far a new balance is from the one expected then. None when there is nothing to compare with."""
    if pot.balance_paise is None or at < pot.balance_at_utc:
        return None
    pairs = _pairs(db, pot)
    return balance_paise - _expected(pot, _members(db, pot), pairs, _set_aside(db, pot, pairs), at)


def summary(db: Session, pot: PotAccount) -> dict:
    from app.services.people import merchant_names  # here, to avoid an import loop
    members, pairs = _members(db, pot), _pairs(db, pot)
    given = _set_aside(db, pot, pairs)
    given_ids, months = {t.id for t in given}, {_month(t) for t in given}

    total_in = sum(t.amount_paise for t in given)
    used, to_put_back, payouts = 0, 0, []
    names = merchant_names(db)
    for t in members:
        if t.transaction_type == "debit":
            if is_borrowed(t):
                to_put_back += t.amount_paise
                continue
            used += t.amount_paise
            payouts.append({
                "id": t.id, "date": ist_date(t).isoformat(), "amount_inr": t.amount_paise / 100.0,
                "name": names.get(t.merchant_clean, (t.merchant_clean or t.merchant_raw or "No name", None))[0] if not t.own_name else t.own_name,
                "category": t.category or "Uncategorized", "notes": t.notes})
        elif _is_mine(pot, t):
            sent = pairs.get(t.id)
            if sent and sent.id in given_ids:
                continue
            if not sent and t.amount_paise == pot.monthly_paise and _month(t) not in months:
                total_in += t.amount_paise  # its bank message for the money leaving never came
                months.add(_month(t))
                continue
            # Never below zero: what was borrowed before the ledger began is not in it
            to_put_back = max(0, to_put_back - t.amount_paise)

    expected = _expected(pot, members, pairs, given)
    # Everything in the account is put aside, also from before the ledger began: with a real
    # balance to go by, what is left is what the bank holds and what is still to be put back
    left = total_in - used if expected is None else expected + to_put_back
    first = _live(db).order_by(Transaction.transacted_at_utc).first()
    return {
        "ledger_from": ist_date(first).isoformat() if first else None,
        "earlier_inr": (left + used - total_in) / 100.0,
        "in_inr": total_in / 100.0, "used_inr": used / 100.0, "left_inr": left / 100.0,
        "to_put_back_inr": to_put_back / 100.0,
        "expected_inr": None if expected is None else expected / 100.0,
        "payouts": payouts[::-1],
    }


def release(db: Session, pot: PotAccount) -> None:
    db.query(Transaction).filter(Transaction.fund_id == pot.id).update({"fund_id": None}, synchronize_session="fetch")
