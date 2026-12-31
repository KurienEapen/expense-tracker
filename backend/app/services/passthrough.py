"""Money that goes out and comes back, from anyone: neither spending nor income."""
from datetime import datetime

from sqlalchemy.orm import Session

from app.categorizer.money_movement import PASS_THROUGH
from app.models.passthrough import PassItem, PassReturn
from app.models.transaction import Transaction
from app.services.spend import day_at


class PassError(ValueError):
    pass


def returned(db: Session, item: PassItem) -> int:
    return sum(r.amount_paise for r in db.query(PassReturn).filter(PassReturn.item_id == item.id))


def sync(db: Session) -> None:
    """One open item per payment marked Pass-through; entries changed since are dropped."""
    for item in db.query(PassItem).filter(PassItem.txn_id.isnot(None), PassItem.closed_at_utc.is_(None)):
        txn = db.get(Transaction, item.txn_id)
        if not txn or txn.status == "ignored" or txn.category != PASS_THROUGH:
            db.query(PassReturn).filter(PassReturn.item_id == item.id).delete()
            db.delete(item)
    for link in db.query(PassReturn):
        receipt = db.get(Transaction, link.txn_id)
        if not receipt or receipt.status == "ignored" or receipt.category != PASS_THROUGH:
            db.delete(link)
    db.flush()
    known = {i.txn_id for i in db.query(PassItem)}
    for txn in db.query(Transaction).filter(
            Transaction.category == PASS_THROUGH, Transaction.transaction_type == "debit",
            Transaction.status != "ignored"):
        if txn.id not in known:
            db.add(PassItem(txn_id=txn.id, amount_paise=txn.amount_paise,
                            note=txn.merchant_clean, paid_at_utc=txn.transacted_at_utc))
    db.commit()


def waiting(db: Session) -> list:
    """[(item, paise still to come)], oldest first."""
    sync(db)
    items = db.query(PassItem).filter(PassItem.closed_at_utc.is_(None)).order_by(PassItem.paid_at_utc)
    return [(i, i.amount_paise - returned(db, i)) for i in items if i.amount_paise > returned(db, i)]


def receive(db: Session, receipt: Transaction, item_ids: list) -> None:
    """
    Marks money received as Pass-through and sets it against the chosen items in turn.
    With none chosen it answers a payment older than the records.
    """
    if receipt.transaction_type != "credit":
        raise PassError("Only money received can bring a payment back")
    db.query(PassReturn).filter(PassReturn.txn_id == receipt.id).delete()
    receipt.category = PASS_THROUGH
    receipt.needs_review = False
    receipt.review_source = "user"
    receipt.reviewed_at_utc = datetime.utcnow()
    db.flush()
    left = receipt.amount_paise
    for item_id in item_ids:
        item = db.get(PassItem, item_id)
        if not item or item.closed_at_utc:
            raise PassError("That payment is no longer waiting")
        part = min(left, item.amount_paise - returned(db, item))
        if part > 0:
            db.add(PassReturn(item_id=item.id, txn_id=receipt.id, amount_paise=part))
            db.flush()
            left -= part
    db.commit()


def write_off(db: Session, item: PassItem, category: str) -> None:
    """What will not come back becomes an ordinary expense."""
    owed = item.amount_paise - returned(db, item)
    if owed <= 0 or item.closed_at_utc:
        raise PassError("Nothing is left to write off")
    txn = db.get(Transaction, item.txn_id) if item.txn_id else None
    if txn:
        txn.category = category
        txn.review_source = "user"
        if owed < txn.amount_paise:
            # Only the part that stayed away counts
            txn.is_split, txn.my_share_paise, txn.reimbursable_paise = True, owed, 0
            txn.split_ratio_label = "came back in part"
    else:
        db.add(Transaction(
            source="manual", issuer="No bank message", card_type="friend", transaction_type="debit",
            amount_paise=owed, currency="INR", merchant_raw=item.note, merchant_clean=item.note,
            category=category, review_source="user", transacted_at_utc=day_at(),
            status="settled", split_state="just_me"))
    item.closed_at_utc = datetime.utcnow()
    db.commit()
