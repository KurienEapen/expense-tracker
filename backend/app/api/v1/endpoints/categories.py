from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.transaction import Transaction
from app.api.v1.endpoints.transactions import TransactionResponse
from app.categorizer.catalog import all_categories
from app.categorizer.types import type_options
from app.services import category as categories
from app.services.people import is_linked
from app.services.spend import IST
from app.categorizer.service import (
    learn_and_categorize,
    assign_category,
    same_merchant_entries,
    remembered_category,
    suggested_category,
    categorize_all_transactions,
)

router = APIRouter()

from app.models.custom_category import CustomCategory

class CategorizeRequest(BaseModel):
    category: str

class CategorizeResponse(BaseModel):
    transaction: TransactionResponse
    learned_rule_pattern: Optional[str]
    message: str

class BatchCategorizeResponse(BaseModel):
    total: int
    auto_categorized: int
    needs_review: int

class CreateCategoryRequest(BaseModel):
    name: str

class CustomCategoryResponse(BaseModel):
    id: int
    name: str
    created_at_utc: datetime
    entries: int = 0
    used: bool = False  # by entries, rules or a budget: deleting it asks where those go

    class Config:
        from_attributes = True

@router.get("/types")
def get_types(db: Session = Depends(get_db)):
    """The type and category choices, for both the website and the phone app."""
    return type_options(get_category_catalog(db))


@router.get("/catalog", response_model=List[str])
def get_category_catalog(db: Session = Depends(get_db)):
    """
    Returns list of all available standard categories merged with user-defined custom categories.
    """
    standard_categories = all_categories()
    custom_names = [c.name for c in categories.added(db)]
    
    merged = []
    for c in standard_categories:
        if c not in merged and c != "Other":
            merged.append(c)
    for c in custom_names:
        if c not in merged and c != "Other":
            merged.append(c)
    if "Other" not in merged:
        merged.append("Other")
    return merged

@router.get("/custom", response_model=List[CustomCategoryResponse])
def list_custom_categories(db: Session = Depends(get_db)):
    """
    Returns list of user-created custom categories.
    """
    return [CustomCategoryResponse(id=c.id, name=c.name, created_at_utc=c.created_at_utc, **categories.uses(db, c.name))
            for c in categories.added(db)]

@router.post("", response_model=CustomCategoryResponse, status_code=status.HTTP_201_CREATED)
def create_custom_category(
    payload: CreateCategoryRequest,
    db: Session = Depends(get_db)
):
    """
    Adds a category of the user's own, from the website or the phone.
    """
    try:
        return categories.add(db, payload.name)
    except categories.CategoryError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))

@router.delete("/custom/{category_id}")
def delete_custom_category(
    category_id: int,
    move_to: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    """
    Deletes a category the user added. One in use needs another to move everything to.
    """
    cat = db.query(CustomCategory).filter(CustomCategory.id == category_id).first()
    if not cat:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Custom category #{category_id} not found"
        )
    name = cat.name
    try:
        moved = categories.delete(db, cat, move_to)
    except categories.CategoryError as err:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(err))
    return {"status": "success", "message": f"Category '{name}' removed", "moved": moved}

@router.get("/unreviewed", response_model=List[TransactionResponse])
def get_unreviewed_transactions(
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db)
):
    """
    Fetches only ambiguous transactions requiring quick 1-tap user review.
    """
    items = db.query(Transaction).filter(
        Transaction.needs_review == True,
        Transaction.status != "ignored"
    ).order_by(Transaction.transacted_at_utc.desc()).limit(limit).all()
    out = []
    for t in items:
        response = TransactionResponse.from_orm_model(t)
        response.suggested_category = suggested_category(db, t)
        out.append(response)
    return out

@router.post("/{txn_id}/categorize", response_model=CategorizeResponse)
def submit_category(
    txn_id: int,
    payload: CategorizeRequest,
    db: Session = Depends(get_db)
):
    """
    1-tap category assignment for an ambiguous transaction:
    - Sets transaction category and removes from review queue.
    - Saves merchant into long-term memory so future expenses from this merchant are silent.
    - Cascades category to any other pending transactions matching this merchant.
    """
    txn = learn_and_categorize(db, txn_id, payload.category, review_source="user")
    if not txn:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transaction with id {txn_id} not found"
        )

    return CategorizeResponse(
        transaction=TransactionResponse.from_orm_model(txn),
        learned_rule_pattern=txn.merchant_clean.lower() if txn.merchant_clean else None,
        message=f"Categorized as '{payload.category}'. Merchant memory updated."
    )

class AssignRequest(BaseModel):
    category: str
    apply_to_others: bool = False
    other_ids: Optional[List[int]] = None  # only these, when the user picks some
    remember: bool = False
    forget: bool = False  # stop remembering this name


def _find(db: Session, txn_id: int) -> Transaction:
    txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
    if not txn:
        raise HTTPException(status_code=404, detail=f"Transaction with id {txn_id} not found")
    return txn


@router.get("/{txn_id}/same-merchant")
def count_same_merchant(txn_id: int, db: Session = Depends(get_db)):
    """How many other entries a change could also apply to, and what was picked last time."""
    txn = _find(db, txn_id)
    others = sorted(same_merchant_entries(db, txn), key=lambda t: t.transacted_at_utc, reverse=True)
    return {
        "count": len(others), "suggestion": suggested_category(db, txn),
        "remembered": remembered_category(db, txn),
        "entries": [{
            "id": t.id, "date": (t.transacted_at_utc + IST).date().isoformat(),
            "amount_inr": t.amount_paise / 100.0, "transaction_type": t.transaction_type,
            "category": t.category or "Uncategorized", "account": t.issuer,
            "message": t.raw_message.body if t.raw_message else None,
        } for t in others],
    }


@router.post("/{txn_id}/assign", response_model=List[TransactionResponse])
def assign(txn_id: int, payload: AssignRequest, db: Session = Depends(get_db)):
    """Changes the category or type of an entry from the transactions list."""
    if not payload.category.strip():
        raise HTTPException(status_code=422, detail="Category is required")
    if is_linked(db, txn_id):
        raise HTTPException(status_code=409, detail="This repayment is linked to a person. Undo it on the Owed page first.")
    txn = _find(db, txn_id)
    # A typing mistake, or a list from before a category was deleted, must not make a stray one
    category = payload.category if payload.category == txn.category else categories.known(db, payload.category)
    if not category:
        raise HTTPException(status_code=422, detail=f"There is no category called {payload.category.strip()}")
    changed = assign_category(db, txn, category,
                              payload.apply_to_others, payload.remember, payload.other_ids, payload.forget)
    return [TransactionResponse.from_orm_model(t) for t in changed]


@router.post("/batch-run", response_model=BatchCategorizeResponse)
def batch_categorize_all(db: Session = Depends(get_db)):
    """
    Runs multi-tier auto-categorizer across all stored transactions in database.
    """
    stats = categorize_all_transactions(db)
    return BatchCategorizeResponse(**stats)

class IgnoreRuleResponse(BaseModel):
    id: int
    pattern: str
    pattern_type: str
    sender_filter: Optional[str]
    description: Optional[str]
    sample_text: Optional[str]
    match_count: int
    is_active: bool
    created_at_utc: datetime

    class Config:
        from_attributes = True

class DismissNonTransactionalResponse(BaseModel):
    transaction_id: int
    rule: Optional[IgnoreRuleResponse] = None
    cascaded_count: int
    message: str

@router.post("/{txn_id}/dismiss-non-transactional", response_model=DismissNonTransactionalResponse)
def dismiss_transaction_as_non_expense(
    txn_id: int,
    db: Session = Depends(get_db)
):
    """
    Dismisses a falsely categorized transaction as non-transactional:
    1. Extracts an intelligent ignore pattern from the raw SMS.
    2. Persists an IgnoreRule so future messages are discarded at ingestion.
    3. Sets transaction status to 'ignored'.
    4. Automatically cascades to all matching pending unreviewed items.
    """
    from app.categorizer.ignore_service import dismiss_as_non_transactional
    txn = dismiss_as_non_transactional(db, txn_id)
    if not txn:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transaction with id {txn_id} not found"
        )

    return DismissNonTransactionalResponse(
        transaction_id=txn.id,
        rule=None,
        cascaded_count=0,
        message="Removed this one entry. No rule was created."
    )

@router.get("/ignore-rules", response_model=List[IgnoreRuleResponse])
def list_ignore_rules(db: Session = Depends(get_db)):
    """
    Lists all learned ignore rules so the user can inspect or delete/undo them.
    """
    from app.categorizer.ignore_service import get_active_ignore_rules
    rules = get_active_ignore_rules(db)
    return [
        IgnoreRuleResponse.from_orm(r) if hasattr(IgnoreRuleResponse, "from_orm") else IgnoreRuleResponse.model_validate(r)
        for r in rules
    ]

@router.delete("/ignore-rules/{rule_id}")
def delete_rule(rule_id: int, db: Session = Depends(get_db)):
    """
    Deactivates an ignore rule so the pattern is no longer ignored.
    """
    from app.categorizer.ignore_service import delete_ignore_rule
    success = delete_ignore_rule(db, rule_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ignore rule with id {rule_id} not found"
        )
    return {"status": "success", "message": f"Rule {rule_id} deleted"}

