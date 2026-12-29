from datetime import datetime
from typing import Dict, Optional
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.merchant_rule import MerchantRule
from app.models.transaction import Transaction
from app.categorizer.engine import categorize_transaction
from app.categorizer.money_movement import classify_movement, is_bank_credit

def apply_categorization_to_transaction(db: Session, txn: Transaction) -> bool:
    """
    Applies categorizer to a single transaction.
    """
    if txn.review_source in (None, "auto"):
        learned = txn.merchant_clean and db.query(MerchantRule).filter(
            MerchantRule.pattern == txn.merchant_clean.strip().lower()).first()
        raw = txn.raw_message
        movement = None if learned else classify_movement(
            raw.body if raw else "", txn.merchant_clean, txn.transaction_type)
        if movement:
            txn.category = movement
            txn.needs_review = False
            txn.review_source = "auto"
            txn.reviewed_at_utc = datetime.utcnow()
            return True

    if txn.review_source in (None, "auto") and txn.raw_message and is_bank_credit(
            txn.raw_message.body, txn.transaction_type):
        txn.category = "Transfers"
        txn.needs_review = False
        txn.review_source = "auto"
        txn.reviewed_at_utc = datetime.utcnow()
        return True

    res = categorize_transaction(
        db=db,
        merchant=txn.merchant_clean,
        transaction_type=txn.transaction_type,
        category_override=txn.category
    )
    txn.category = res.category
    txn.needs_review = res.needs_review
    if not res.needs_review:
        txn.review_source = "auto"
        txn.reviewed_at_utc = datetime.utcnow()
    return not res.needs_review

from app.categorizer.catalog import normalize_category_name

def learn_and_categorize(
    db: Session,
    txn_id: int,
    category: str,
    review_source: str = "user"
) -> Optional[Transaction]:
    """
    Saves user-selected category for a transaction, marks it reviewed,
    persists a learned rule in merchant_rules memory, and cascades
    the new category to any other pending transactions with the same merchant!
    """
    txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
    if not txn:
        return None

    canonical_cat = normalize_category_name(category)

    txn.category = canonical_cat
    txn.needs_review = False
    txn.review_source = review_source
    txn.reviewed_at_utc = datetime.utcnow()

    # Learn merchant memory rule if clean merchant is known
    if txn.merchant_clean:
        pattern = txn.merchant_clean.strip().lower()
        existing_rule = db.query(MerchantRule).filter(MerchantRule.pattern == pattern).first()
        if existing_rule:
            existing_rule.category = canonical_cat
            existing_rule.updated_at_utc = datetime.utcnow()
        else:
            new_rule = MerchantRule(
                pattern=pattern,
                category=canonical_cat,
                is_user_defined=True,
                confidence=1.0,
                created_at_utc=datetime.utcnow()
            )
            db.add(new_rule)

        # Cascade rule to any other uncategorized transactions with the same merchant
        other_txns = db.query(Transaction).filter(
            Transaction.merchant_clean.ilike(txn.merchant_clean),
            Transaction.needs_review == True
        ).all()
        for other in other_txns:
            other.category = canonical_cat
            other.needs_review = False
            other.review_source = "learned_cascade"
            other.reviewed_at_utc = datetime.utcnow()

    db.commit()
    db.refresh(txn)
    return txn

def categorize_all_transactions(db: Session) -> Dict[str, int]:
    """
    Runs auto-categorizer across all stored transactions in database.
    """
    transactions = db.query(Transaction).all()
    total = len(transactions)
    auto_count = 0
    review_count = 0

    for txn in transactions:
        auto = apply_categorization_to_transaction(db, txn)
        if auto:
            auto_count += 1
        else:
            review_count += 1

    db.commit()
    return {
        "total": total,
        "auto_categorized": auto_count,
        "needs_review": review_count,
    }


def same_merchant_entries(db: Session, txn: Transaction) -> list:
    """Other entries in the same direction from exactly this merchant; none if it has no name."""
    name = (txn.merchant_clean or "").strip().lower()
    if name in ("", "transaction"):
        return []
    return db.query(Transaction).filter(
        func.lower(func.trim(Transaction.merchant_clean)) == name,
        Transaction.transaction_type == txn.transaction_type,
        Transaction.status != "ignored",
        Transaction.id != txn.id,
        Transaction.category.notin_(["Repayments", "Repayment"]),
    ).all()


def assign_category(db: Session, txn: Transaction, category: str,
                    apply_to_others: bool, remember: bool) -> list:
    """
    Sets the category picked by hand. Unlike learn_and_categorize, nothing else changes
    unless asked for. Returns every entry that changed.
    """
    category = normalize_category_name(category)
    others = same_merchant_entries(db, txn)
    changed = [txn] + (others if apply_to_others else [])
    for entry in changed:
        entry.category = category
        entry.needs_review = category == "Uncategorized"
        entry.review_source = "user"
        entry.reviewed_at_utc = datetime.utcnow()

    name = (txn.merchant_clean or "").strip().lower()
    if remember and name not in ("", "transaction") and category != "Uncategorized":
        rule = db.query(MerchantRule).filter(MerchantRule.pattern == name).first()
        if rule:
            rule.category = category
        else:
            db.add(MerchantRule(pattern=name, category=category, is_user_defined=True, confidence=1.0))
    db.commit()
    return changed


def suggested_category(db: Session, txn: Transaction) -> Optional[str]:
    """
    What was last picked by hand for this merchant. Offered, never applied: one person
    can be paid for different things, so only a remembered rule files them by itself.
    """
    name = (txn.merchant_clean or "").strip().lower()
    if name in ("", "transaction"):
        return None
    last = db.query(Transaction).filter(
        func.lower(func.trim(Transaction.merchant_clean)) == name,
        Transaction.transaction_type == txn.transaction_type,
        Transaction.review_source == "user",
        Transaction.status != "ignored",
        Transaction.id != txn.id,
        Transaction.category.notin_(["Uncategorized", "Repayments", "Repayment"]),
    ).order_by(Transaction.reviewed_at_utc.desc()).first()
    return last.category if last else None
