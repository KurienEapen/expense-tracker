from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.merchant_rule import MerchantRule
from app.models.transaction import Transaction

router = APIRouter()

class MerchantRuleRequest(BaseModel):
    pattern: Optional[str] = None
    merchant_pattern: Optional[str] = None
    category: Optional[str] = None
    target_category: Optional[str] = None
    past_entries: bool = True  # False when a deleted rule is put back

    @property
    def rule_pattern(self) -> str:
        return self.merchant_pattern or self.pattern or ""

    @property
    def rule_category(self) -> str:
        return self.target_category or self.category or ""

class MerchantRuleResponse(BaseModel):
    id: int
    pattern: str
    merchant_pattern: str
    category: str
    target_category: str
    is_user_defined: bool
    confidence: float
    created_at_utc: datetime
    updated_at_utc: datetime
    matched_count: int = 0  # entries with exactly this name, when a rule is saved
    updated_count: int = 0  # how many of them the rule changed

    class Config:
        from_attributes = True

# Categories the app chose by itself; anything else was the user's own answer
_CHOSEN_BY_APP = ("auto", "learned_cascade", "user_rule_cascade", "amount_rule")

@router.get("/merchant", response_model=List[MerchantRuleResponse])
def list_merchant_rules(db: Session = Depends(get_db)):
    """
    Lists all active custom merchant categorization rules.
    """
    rules = db.query(MerchantRule).order_by(MerchantRule.updated_at_utc.desc()).all()
    return [
        MerchantRuleResponse(
            id=r.id,
            pattern=r.pattern,
            merchant_pattern=r.pattern,
            category=r.category,
            target_category=r.category,
            is_user_defined=r.is_user_defined,
            confidence=r.confidence,
            created_at_utc=r.created_at_utc,
            updated_at_utc=r.updated_at_utc
        )
        for r in rules
    ]

@router.post("/merchant", response_model=MerchantRuleResponse)
def create_or_update_merchant_rule(
    payload: MerchantRuleRequest,
    db: Session = Depends(get_db)
):
    """
    Creates or updates a merchant rule. It covers that exact name, for new payments and
    for past ones the app filed itself. Categories picked by hand and repayments stay.
    """
    clean_pattern = payload.rule_pattern.strip().lower()
    target_cat = payload.rule_category.strip()

    if not clean_pattern or not target_cat:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pattern and category are required"
        )

    rule = db.query(MerchantRule).filter(MerchantRule.pattern == clean_pattern).first()
    if rule:
        rule.category = target_cat
        rule.is_user_defined = True
        rule.confidence = 1.0
        rule.updated_at_utc = datetime.utcnow()
    else:
        rule = MerchantRule(
            pattern=clean_pattern,
            category=target_cat,
            is_user_defined=True,
            confidence=1.0,
            created_at_utc=datetime.utcnow(),
            updated_at_utc=datetime.utcnow()
        )
        db.add(rule)

    # Exact names, as for new payments: part of a name also hits unrelated merchants
    matching = db.query(Transaction).filter(
        Transaction.status != "ignored",
        func.lower(func.trim(Transaction.merchant_clean)) == clean_pattern
    ).all() if payload.past_entries else []
    updated = 0
    for txn in matching:
        by_hand = txn.category != "Uncategorized" and (txn.review_source or "auto") not in _CHOSEN_BY_APP
        if by_hand or txn.category in ("Repayments", "Repayment"):
            continue
        txn.category = target_cat
        txn.needs_review = False
        txn.review_source = "user_rule_cascade"
        txn.reviewed_at_utc = datetime.utcnow()
        updated += 1

    db.commit()
    db.refresh(rule)
    return MerchantRuleResponse(
        id=rule.id,
        pattern=rule.pattern,
        merchant_pattern=rule.pattern,
        category=rule.category,
        target_category=rule.category,
        is_user_defined=rule.is_user_defined,
        confidence=rule.confidence,
        created_at_utc=rule.created_at_utc,
        updated_at_utc=rule.updated_at_utc,
        matched_count=len(matching),
        updated_count=updated
    )

@router.delete("/merchant/{rule_id}")
def delete_merchant_rule(rule_id: int, db: Session = Depends(get_db)):
    """
    Deletes a merchant rule.
    """
    rule = db.query(MerchantRule).filter(MerchantRule.id == rule_id).first()
    if not rule:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Rule {rule_id} not found"
        )
    db.delete(rule)
    db.commit()
    return {"status": "success", "message": f"Rule {rule_id} deleted"}
