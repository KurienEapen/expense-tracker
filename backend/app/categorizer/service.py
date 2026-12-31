import re
from datetime import datetime
from typing import Dict, Optional
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.merchant_rule import MerchantRule
from app.models.transaction import Transaction
from app.categorizer.engine import categorize_transaction
from app.categorizer.money_movement import SET_ASIDE, classify_movement, is_bank_credit
from app.categorizer.types import DIVIDENDS, MEAL_WALLET

def apply_categorization_to_transaction(db: Session, txn: Transaction) -> bool:
    """
    Applies categorizer to a single transaction.
    """
    from app.services import amount_rule  # here, to avoid an import loop
    if txn.review_source in ("account_rule", amount_rule.SOURCE):
        return True

    standing = txn.review_source in (None, "auto") and amount_rule.find(db, txn)
    if standing:
        amount_rule.fill_in(standing, txn)
        if txn.review_source == amount_rule.SOURCE:
            return True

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

    body = txn.raw_message.body if txn.raw_message else ""
    meal = txn.transaction_type == "credit" and "meal wallet" in body.lower() and "credited" in body.lower()
    if txn.review_source in (None, "auto") and (meal or is_bank_credit(body, txn.transaction_type)):
        txn.category = MEAL_WALLET if meal else DIVIDENDS
        txn.needs_review = False
        txn.review_source = "auto"
        txn.reviewed_at_utc = datetime.utcnow()
        return True

    from app.services.people import business_category  # here, to avoid an import loop
    # A business the user gave a category covers all of its bank spellings
    chosen = (txn.review_source in (None, "auto") and txn.transaction_type == "debit"
              and business_category(db, txn.merchant_clean))
    if chosen:
        txn.category = chosen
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

from app.categorizer.catalog import match_catalog_category, normalize_category_name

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
                    apply_to_others: bool, remember: bool, other_ids: Optional[list] = None,
                    forget: bool = False) -> list:
    """
    Sets the category picked by hand. Unlike learn_and_categorize, nothing else changes
    unless asked for. Returns every entry that changed.
    """
    category = normalize_category_name(category)
    others = same_merchant_entries(db, txn)
    if other_ids is not None:
        changed = [txn] + [t for t in others if t.id in other_ids]
    else:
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
    elif forget:
        # Unticked by the user, so it isn't learned again from this same answer either
        db.query(MerchantRule).filter(MerchantRule.pattern == name).delete()
    elif category != "Uncategorized":
        db.flush()
        _learn_shop(db, txn, category)
    db.commit()
    return changed


_SHOP_WORDS = re.compile(
    r"\b(traders?|stores?|mart|hotel|restaurant|cafe|bakery|bakes|foods?|supermarket|hypermarket|medicals?|"
    r"pharmacy|textiles?|agencies|enterprises|ltd|limited|pvt|fuels?|petroleum|petrol|studio|salon|cinemas?)\b", re.I)
_PERSON_TITLE = re.compile(r"^\s*(mr|mrs|ms|dr)\.?\s", re.I)


def _learn_shop(db: Session, txn: Transaction, category: str) -> None:
    """
    A shop given the same category twice is remembered. People are not: one person can be
    paid for different things. A card payment or a business word marks a shop.
    """
    name = (txn.merchant_clean or "").strip().lower()
    # Named by hand, this one entry says nothing about the bank's name
    if txn.own_name or name in ("", "transaction") or txn.transaction_type != "debit" or _PERSON_TITLE.match(name):
        return
    if txn.card_type not in ("credit", "prepaid", "debit") and not _SHOP_WORDS.search(name):
        return
    from app.services.people import person_for_spelling  # here, to avoid an import loop
    holder = person_for_spelling(db, name)
    if holder and holder.kind == "person" and not holder.guessed:
        return
    picked = {row.category for row in same_merchant_entries(db, txn) if row.review_source == "user" and not row.own_name}
    if picked != {category}:
        return
    rule = db.query(MerchantRule).filter(MerchantRule.pattern == name).first()
    if rule:
        rule.category = category
    else:
        db.add(MerchantRule(pattern=name, category=category, is_user_defined=True, confidence=1.0))


def remembered_category(db: Session, txn: Transaction) -> Optional[str]:
    """The category future entries from this name are filed under, if one is remembered."""
    name = (txn.merchant_clean or "").strip().lower()
    rule = db.query(MerchantRule).filter(MerchantRule.pattern == name).first()
    return rule.category if rule else None


def category_for_name(db: Session, name: str, txn: Optional[Transaction] = None) -> Optional[str]:
    """What a name typed for one entry usually is: as last time, else as the app knows that business."""
    from app.services.people import business_category  # here, to avoid an import loop
    wanted = " ".join(name.split()).lower()
    if not wanted:
        return None
    last = db.query(Transaction).filter(
        func.lower(Transaction.own_name) == wanted, Transaction.status != "ignored",
        Transaction.transaction_type == (txn.transaction_type if txn else "debit"),
        Transaction.id != (txn.id if txn else 0), Transaction.category.isnot(None),
        Transaction.category.notin_(["Uncategorized", "Repayments", "Repayment"]),
    ).order_by(Transaction.transacted_at_utc.desc()).first()
    if last:
        return last.category
    if txn and txn.transaction_type != "debit":
        return None
    rule = db.query(MerchantRule).filter(MerchantRule.pattern == wanted).first()
    return business_category(db, name) or (rule.category if rule else match_catalog_category(name))


def suggested_category(db: Session, txn: Transaction) -> Optional[str]:
    """
    What was last picked by hand for this merchant. Offered, never applied: one person
    can be paid for different things, so only a remembered rule files them by itself.
    """
    from app.services import set_aside  # here, to avoid an import loop
    if txn.own_name:
        return category_for_name(db, txn.own_name, txn)
    name = (txn.merchant_clean or "").strip().lower()
    if name in ("", "transaction"):
        return SET_ASIDE if set_aside.looks_regular(db, txn) else None
    last = db.query(Transaction).filter(
        func.lower(func.trim(Transaction.merchant_clean)) == name,
        Transaction.transaction_type == txn.transaction_type,
        Transaction.review_source == "user",
        Transaction.own_name.is_(None),
        Transaction.status != "ignored",
        Transaction.id != txn.id,
        Transaction.category.notin_(["Uncategorized", "Repayments", "Repayment"]),
    ).order_by(Transaction.reviewed_at_utc.desc()).first()
    return last.category if last else None
