"""
Standing instructions whose bank messages are word for word the same (BIL*NEFT*IN12).
Only the amount tells them apart, so the user names one and the rest of that amount follow.
"""
import re
from datetime import datetime
from typing import List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.categorizer.money_movement import SET_ASIDE
from app.models.amount_rule import AmountRule
from app.models.transaction import Transaction

SOURCE = "amount_rule"
_STANDING = re.compile(r"^BIL\*NEFT\*", re.I)
# Decided entry by entry, or by the set-aside account's own rule: only the name is reused
_NAME_ONLY = ("", "Uncategorized", SET_ASIDE, "Repayments", "Repayment", "Pass-through")


def fits(txn: Transaction) -> bool:
    return (txn.transaction_type == "debit" and bool(_STANDING.match(txn.merchant_raw or ""))
            and (txn.merchant_clean or "").strip().lower() in ("", "transaction"))


def find(db: Session, txn: Transaction) -> Optional[AmountRule]:
    if not fits(txn):
        return None
    return db.query(AmountRule).filter(
        AmountRule.issuer == (txn.issuer or ""), AmountRule.card_last4 == (txn.card_last4 or ""),
        AmountRule.bank_text == txn.merchant_raw, AmountRule.amount_paise == txn.amount_paise).first()


def alike(db: Session, txn: Transaction) -> List[Transaction]:
    """The other payments of this standing instruction."""
    return [t for t in db.query(Transaction).filter(
        Transaction.merchant_raw == txn.merchant_raw, Transaction.amount_paise == txn.amount_paise,
        func.coalesce(Transaction.issuer, "") == (txn.issuer or ""),
        func.coalesce(Transaction.card_last4, "") == (txn.card_last4 or ""),
        Transaction.status != "ignored", Transaction.id != txn.id) if fits(t)]


def fill_in(rule: AmountRule, txn: Transaction, old_name: Optional[str] = None) -> bool:
    """Names and files one entry. What the user has named or sorted on it stays."""
    before = (txn.own_name, txn.category)
    if not txn.own_name or txn.own_name == old_name:
        txn.own_name = rule.name
    if rule.category and txn.category in (None, "Uncategorized") and txn.review_source != "user":
        txn.category, txn.needs_review = rule.category, False
        txn.review_source, txn.reviewed_at_utc = SOURCE, datetime.utcnow()
    return (txn.own_name, txn.category) != before


def remember(db: Session, txn: Transaction) -> int:
    """This entry's name and category become the rule. Returns how many others changed."""
    rule = find(db, txn)
    old_name = rule.name if rule else None
    if not rule:
        rule = AmountRule(issuer=txn.issuer or "", card_last4=txn.card_last4 or "",
                          bank_text=txn.merchant_raw, amount_paise=txn.amount_paise)
        db.add(rule)
    rule.name = txn.own_name
    rule.category = None if (txn.category or "") in _NAME_ONLY else txn.category
    changed = sum(fill_in(rule, t, old_name) for t in alike(db, txn))
    db.commit()
    return changed


def forget(db: Session, txn: Transaction) -> None:
    """New payments arrive unnamed again; those already named keep their names."""
    rule = find(db, txn)
    if rule:
        db.delete(rule)
        db.commit()
