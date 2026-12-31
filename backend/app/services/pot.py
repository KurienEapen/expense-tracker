"""
Rules for an account that collects money for a shared payment:
  - the user's transfer into it is their share, counted as spending
  - other people's deposits are not income
  - what the account pays out is not counted again
"""
from datetime import timedelta

from sqlalchemy.orm import Session

from app.categorizer.money_movement import POT_CONTRIBUTION, SELF_TRANSFER
from app.models.pot import PotAccount, PotChange
from app.models.transaction import Transaction
from app.parser.normalizer import is_self_account_transfer
from app.services import set_aside

RULE = "account_rule"
# Charges the bank takes from the account are real spending and stay as they are
_PAYOUT_CATEGORIES = (None, "Uncategorized", SELF_TRANSFER, "Loans")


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
