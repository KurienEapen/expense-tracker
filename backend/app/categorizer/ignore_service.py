import re
from datetime import datetime
from typing import List, Optional, Tuple
from sqlalchemy.orm import Session
from app.models.people import BalanceEntry
from app.models.transaction import Transaction
from app.models.raw_message import RawMessage
from app.models.ignore_rule import IgnoreRule

def dismiss_as_non_transactional(db: Session, txn_id: int) -> Optional[Transaction]:
    """
    Removes one transaction the user says is not an expense. Deliberately creates no
    ignore rule: rules built from a message's first words blocked real bank alerts.
    """
    txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
    if not txn:
        return None
    from app.services.people import clear_shares  # here, to avoid an import loop
    txn.status = "ignored"
    # Nobody owes anything on an entry that does not count, or has paid for it
    clear_shares(db, txn)
    for entry in db.query(BalanceEntry).filter(BalanceEntry.txn_id == txn.id):
        db.delete(entry)
    txn.split_state = None
    txn.needs_review = False
    txn.category = "Non-Expense"
    txn.review_source = "user_dismissed"
    txn.reviewed_at_utc = datetime.utcnow()
    db.commit()
    db.refresh(txn)
    return txn

def get_active_ignore_rules(db: Session) -> List[IgnoreRule]:
    """Returns all active learned ignore rules sorted by recency."""
    return db.query(IgnoreRule).filter(
        IgnoreRule.is_active == True
    ).order_by(IgnoreRule.created_at_utc.desc()).all()

def delete_ignore_rule(db: Session, rule_id: int) -> bool:
    """Deletes/deactivates an ignore rule."""
    rule = db.query(IgnoreRule).filter(IgnoreRule.id == rule_id).first()
    if not rule:
        return False
    rule.is_active = False
    db.commit()
    return True

def check_if_message_ignored(db: Session, body: str, sender: Optional[str] = None) -> Optional[IgnoreRule]:
    """
    Checks if an incoming message body matches any active IgnoreRule.
    Used by parser ingestion to skip non-transactional messages at the source.
    """
    rules = get_active_ignore_rules(db)
    clean_sender = sender.split("-")[0].strip().upper() if sender else None

    for rule in rules:
        if rule.sender_filter and clean_sender != rule.sender_filter:
            continue
        try:
            if re.search(rule.pattern, body, re.IGNORECASE):
                rule.match_count += 1
                db.commit()
                return rule
        except re.error:
            continue
    return None
