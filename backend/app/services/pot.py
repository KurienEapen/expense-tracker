"""
Rules for an account that collects money for a shared payment:
  - the user's transfer into it is their share, counted as spending
  - other people's deposits are not income
  - what the account pays out is not counted again
"""
import re
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.categorizer.money_movement import POT_CONTRIBUTION, SELF_TRANSFER
from app.models.pot import PotAccount, PotChange
from app.models.raw_message import RawMessage
from app.models.transaction import Transaction
from app.parser.normalizer import is_self_account_transfer
from app.services import set_aside
from app.services.spend import IST, ist_date

RULE = "account_rule"
# Charges the bank takes from the account are real spending and stay as they are
_PAYOUT_CATEGORIES = (None, "Uncategorized", SELF_TRANSFER, "Loans")
_BALANCE = re.compile(r"\bbal(?:ance)?\b\.?:?\s*(?:is\s*)?(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d+)?)\s*(dr\b)?", re.I)
_INSTALMENT = re.compile(r"\binstall?ment\b.{0,40}?(\d{4})\s+of\s+rs\.?\s*([\d,]+(?:\.\d+)?).{0,60}?\bdue\s+on\s+"
                         r"(\d{2}/\d{2}/\d{4})", re.I | re.S)


def _change(db: Session, pot: PotAccount, txn: Transaction, role: str, category: str, pair=None) -> None:
    db.add(PotChange(
        pot_id=pot.id, txn_id=txn.id, role=role, pair_txn_id=pair,
        prev_category=txn.category, prev_needs_review=txn.needs_review,
        prev_review_source=txn.review_source or "auto"))
    txn.category = category
    txn.needs_review = False
    txn.review_source = RULE


def apply_pots(db: Session) -> int:
    """Brings every entry in line with the pot rules. Safe to run again. Returns how many changed."""
    changed = 0
    for pot in db.query(PotAccount).all():
        if pot.kind == set_aside.KIND:
            changed += set_aside.apply(db, pot)
            continue
        done = {c.txn_id for c in db.query(PotChange)}
        live = db.query(Transaction).filter(Transaction.status != "ignored")
        own = live.filter(Transaction.issuer == pot.issuer, Transaction.card_last4 == pot.card_last4)
        for txn in own.order_by(Transaction.transacted_at_utc):
            if txn.id in done:
                continue
            if txn.transaction_type == "credit":
                mine = txn.category == SELF_TRANSFER or is_self_account_transfer(txn.merchant_clean)
                role, category = ("own_deposit", SELF_TRANSFER) if mine else ("others", POT_CONTRIBUTION)
            elif txn.transaction_type == "debit" and txn.category in _PAYOUT_CATEGORIES:
                role, category = "paid_out", SELF_TRANSFER
            else:
                continue
            _change(db, pot, txn, role, category)
            changed += 1
        db.flush()

        # The same money leaving the user's other account is what they spent
        paired = {c.pair_txn_id for c in db.query(PotChange).filter(PotChange.role == "my_share")}
        done = {c.txn_id for c in db.query(PotChange)}
        deposits = db.query(Transaction).join(PotChange, PotChange.txn_id == Transaction.id).filter(
            PotChange.pot_id == pot.id, PotChange.role == "own_deposit").all()
        for deposit in deposits:
            if deposit.id in paired:
                continue
            window = timedelta(days=3)
            sent = [t for t in live.filter(
                Transaction.transaction_type == "debit",
                Transaction.amount_paise == deposit.amount_paise,
                Transaction.transacted_at_utc >= deposit.transacted_at_utc - window,
                Transaction.transacted_at_utc <= deposit.transacted_at_utc + window)
                if t.id not in done and t.category in _PAYOUT_CATEGORIES
                and (t.issuer, t.card_last4) != (pot.issuer, pot.card_last4)]
            if sent:
                nearest = min(sent, key=lambda t: abs(t.transacted_at_utc - deposit.transacted_at_utc))
                _change(db, pot, nearest, "my_share", pot.category, pair=deposit.id)
                done.add(nearest.id)
                changed += 1
    db.commit()
    return changed


def _paise(amount: str) -> int:
    return round(float(amount.replace(",", "")) * 100)


def _bank_balance(entries) -> Optional[tuple]:
    """(paise, entry) from the newest bank message that gives the account's balance."""
    for txn in reversed(entries):
        found = _BALANCE.search(txn.raw_message.body) if txn.raw_message else None
        if found:
            return _paise(found[1]) * (-1 if found[2] else 1), txn
    return None


def _next_payment(db: Session, payouts) -> Optional[dict]:
    """The instalment the bank says is due, for a loan this account has paid before."""
    paid_to = " ".join(f"{t.merchant_clean or ''} {t.merchant_raw or ''}" for t in payouts)
    today = (datetime.utcnow() + IST).date()
    for (body,) in db.query(RawMessage.body).filter(RawMessage.body.ilike("%instal%due on%")).order_by(
            RawMessage.received_at_utc.desc()):
        found = _INSTALMENT.search(body)
        if not found or not re.search(rf"(?<!\d){found[1]}(?!\d)", paid_to):
            continue
        try:
            due = datetime.strptime(found[3], "%d/%m/%Y").date()
        except ValueError:
            continue
        # Only the newest message for the loan counts: an older one is out of date
        return {"amount_inr": _paise(found[2]) / 100.0, "on": due.isoformat()} if due >= today else None
    return None


def summary(db: Session, pot: PotAccount) -> dict:
    from app.services.people import merchant_names  # here, to avoid an import loop
    live = db.query(Transaction).filter(Transaction.status != "ignored")
    entries = live.filter(Transaction.issuer == pot.issuer, Transaction.card_last4 == pot.card_last4).order_by(
        Transaction.transacted_at_utc, Transaction.id).all()
    known = merchant_names(db)

    def name(t: Transaction) -> str:
        bank = t.merchant_clean or t.merchant_raw or "No name"
        return t.own_name or known.get(t.merchant_clean, (bank, None))[0]

    people, payouts, shared = {}, [], []
    for t in entries:
        if t.transaction_type == "credit":
            mine = t.category == SELF_TRANSFER or is_self_account_transfer(t.merchant_clean)
            person = people.setdefault((mine, "You" if mine else name(t)), [0, []])
            person[0] += t.amount_paise
            month = ist_date(t).strftime("%Y-%m")
            if month not in person[1]:
                person[1].append(month)
            continue
        if t.category in _PAYOUT_CATEGORIES:
            shared.append(t)
        payouts.append({
            "id": t.id, "date": ist_date(t).isoformat(), "amount_inr": t.amount_paise / 100.0, "notes": t.notes,
            "name": t.own_name or ("Loan payment" if pot.category == "Loans" else f"{pot.category} payment")
            if t in shared else name(t),
            "category": pot.category if t in shared else t.category})

    seen = _bank_balance(entries)
    balance = None
    if seen:
        later = entries[entries.index(seen[1]) + 1:]
        balance = {
            "amount_inr": (seen[0] + sum(t.amount_paise if t.transaction_type == "credit" else -t.amount_paise
                                         for t in later)) / 100.0,
            "on": ist_date(seen[1]).isoformat(), "entries_since": len(later),
            # Banks often send no message for the payment out, so a balance goes out of date in days
            "may_be_less": not any(t in shared for t in later)
            and datetime.utcnow() - seen[1].transacted_at_utc > timedelta(days=5)}
    first = live.order_by(Transaction.transacted_at_utc).first()
    return {
        "ledger_from": ist_date(first).isoformat() if first else None,
        "balance": balance,
        "in_inr": sum(paise for paise, _ in people.values()) / 100.0,
        "out_inr": round(sum(p["amount_inr"] for p in payouts), 2),
        "people": [{"name": who, "amount_inr": paise / 100.0, "months": months} for (mine, who), (paise, months)
                   in sorted(people.items(), key=lambda p: (not p[0][0], -p[1][0], p[0][1]))],
        "payouts": payouts[::-1],
        "next_payment": _next_payment(db, shared),
    }


def remove_pot(db: Session, pot: PotAccount) -> None:
    set_aside.release(db, pot)
    for change in db.query(PotChange).filter(PotChange.pot_id == pot.id):
        txn = db.get(Transaction, change.txn_id)
        # An entry the user has since edited by hand keeps their choice
        if txn and txn.review_source == RULE:
            txn.category = change.prev_category
            txn.needs_review = change.prev_needs_review
            txn.review_source = change.prev_review_source
        db.delete(change)
    db.flush()
    db.delete(pot)
    db.commit()
