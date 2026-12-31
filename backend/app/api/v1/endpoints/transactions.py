import hashlib
from datetime import date, timezone
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
import csv
import io
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.categorizer.types import MOVEMENT_TYPE_VALUES
from app.core.database import get_db
from app.models.people import Person
from app.models.transaction import Transaction
from app.schemas.amounts import rupees
from sqlalchemy import case, func
from sqlalchemy.orm import object_session
from app.categorizer.money_movement import NON_SPEND_CATEGORIES, is_bank_credit
from app.services.payee import guesses
from app.services import people
from app.services.people import open_person_for
from app.services.spend import apply_period, ist_date, is_income, is_spend, merchant_is, spend_paise

router = APIRouter()

class TransactionResponse(BaseModel):
    id: int
    raw_message_id: Optional[int]
    source: str
    issuer: str
    card_type: str
    card_last4: Optional[str]
    transaction_type: str
    amount_paise: int
    amount_inr: float
    currency: str
    merchant_raw: Optional[str]
    merchant_clean: Optional[str]
    category: Optional[str]
    transacted_at_utc: datetime
    parsed_by_template_id: Optional[str]
    parser_confidence: float
    status: str
    is_split: bool = False
    split_state: Optional[str] = None
    my_share_inr: Optional[float] = None
    reimbursable_inr: float = 0.0
    split_ratio_label: Optional[str] = None
    is_repayment_candidate: bool = False
    # Whose balance a repayment would change; unconfirmed when only the first name agrees
    repayment_person_id: Optional[int] = None
    repayment_person_name: Optional[str] = None
    repayment_confirmed: bool = False
    counterparty: Optional[str] = None
    person_id: Optional[int] = None
    person_name: Optional[str] = None  # the chosen name, when the bank name is a known one
    person_kind: Optional[str] = None  # person | business
    kind_guessed: bool = False  # worked out from the name, not chosen by the user
    needs_review: bool = False
    location_lat: Optional[float] = None
    location_lng: Optional[float] = None
    location_name: Optional[str] = None
    location_address: Optional[str] = None
    raw_body: Optional[str] = None
    raw_sender: Optional[str] = None
    notes: Optional[str] = None
    tags: List[str] = []
    tag_details: List[dict] = []
    suggested_category: Optional[str] = None

    @classmethod
    def from_orm_model(cls, t: Transaction) -> "TransactionResponse":
        from app.parser.normalizer import extract_counterparty, is_self_account_transfer
        raw_body_text = t.raw_message.body if t.raw_message else ""
        counterparty = t.merchant_clean or extract_counterparty(raw_body_text)
        is_self = is_self_account_transfer(counterparty, raw_body_text)
        settles, settles_confirmed = None, False
        session = object_session(t)
        if (session and t.category not in NON_SPEND_CATEGORIES + ["Repayments", "Repayment"]
                and not is_bank_credit(raw_body_text, t.transaction_type) and counterparty and not is_self
                # a category picked by hand has already answered the question
                and t.review_source not in ("user", "user_dismissed_repayment")):
            settles, settles_confirmed = open_person_for(session, t, counterparty)
        is_repay_cand = settles is not None

        my_share = (t.my_share_paise / 100.0) if getattr(t, 'my_share_paise', None) is not None else (t.amount_paise / 100.0)
        reimbursable = (getattr(t, 'reimbursable_paise', 0) or 0) / 100.0
        person = people.person_for_spelling(session, t.merchant_clean or counterparty) if session else None
        guessed = None
        if session and not person and t.merchant_clean:
            guessed = guesses(session, [t.merchant_clean]).get(t.merchant_clean)

        return cls(
            id=t.id,
            raw_message_id=t.raw_message_id,
            source=t.source,
            issuer=t.issuer,
            card_type=t.card_type,
            card_last4=t.card_last4,
            transaction_type=t.transaction_type,
            amount_paise=t.amount_paise,
            amount_inr=t.amount_paise / 100.0,
            currency=t.currency,
            merchant_raw=t.merchant_raw or counterparty,
            merchant_clean=t.merchant_clean or counterparty,
            category=t.category,
            transacted_at_utc=t.transacted_at_utc.replace(tzinfo=timezone.utc),
            parsed_by_template_id=t.parsed_by_template_id,
            parser_confidence=t.parser_confidence,
            status=t.status,
            is_split=getattr(t, 'is_split', False),
            split_state=t.split_state,
            my_share_inr=my_share,
            reimbursable_inr=reimbursable,
            split_ratio_label=getattr(t, 'split_ratio_label', None),
            is_repayment_candidate=is_repay_cand,
            repayment_person_id=settles.id if settles else None,
            repayment_person_name=settles.name if settles else None,
            repayment_confirmed=settles_confirmed,
            counterparty=counterparty,
            person_id=person.id if person else None,
            person_name=person.name if person else None,
            person_kind=person.kind if person else guessed,
            kind_guessed=person.guessed if person else bool(guessed),
            needs_review=t.needs_review or is_repay_cand,
            location_lat=getattr(t, 'location_lat', None),
            location_lng=getattr(t, 'location_lng', None),
            location_name=getattr(t, 'location_name', None),
            location_address=getattr(t, 'location_address', None),
            raw_body=raw_body_text if raw_body_text else None,
            raw_sender=t.raw_message.sender if t.raw_message else None,
            notes=getattr(t, 'notes', None),
            tags=[tg.name for tg in t.tags] if getattr(t, 'tags', None) else [],
            tag_details=[{"id": tg.id, "name": tg.name, "color": tg.color, "icon": tg.icon} for tg in t.tags] if getattr(t, 'tags', None) else [],
        )

class CategoryStat(BaseModel):
    category: str
    amount_inr: float
    percentage: float
    count: int

class IssuerStat(BaseModel):
    issuer: str
    amount_inr: float
    count: int

class DailyTrendStat(BaseModel):
    date: str
    amount_inr: float

class SummaryStatsResponse(BaseModel):
    app_title: str
    total_spend_inr: float
    net_receivables_inr: float
    i_owe_inr: float = 0.0
    total_transactions_count: int
    unreviewed_count: int
    category_breakdown: List[CategoryStat]
    issuer_breakdown: List[IssuerStat]
    daily_trends: List[DailyTrendStat]
    income_inr: float = 0.0
    movements: List[CategoryStat] = []

def filtered_transactions(
    db: Session,
    issuer: Optional[str] = None,
    card_last4: Optional[str] = None,
    transaction_type: Optional[str] = None,
    category: Optional[str] = None,
    tag: Optional[str] = None,
    search: Optional[str] = None,
    needs_review: Optional[bool] = None,
    start: Optional[date] = None,
    end: Optional[date] = None,
    kind: Optional[str] = None,
    payee: Optional[str] = None,
    merchant: Optional[str] = None,
):
    """The query behind both the transaction list and its totals, so the two cannot disagree."""
    from app.models.tag import Tag
    query = apply_period(db.query(Transaction).filter(Transaction.status != "ignored"), start, end)
    if issuer:
        query = query.filter(Transaction.issuer.ilike(f"%{issuer}%"))
    if card_last4:
        query = query.filter(Transaction.card_last4 == card_last4)
    if transaction_type:
        query = query.filter(Transaction.transaction_type == transaction_type)
    if category:
        query = query.filter(Transaction.category == category)
    if kind:
        # "spending" and "income" are whatever is not one of the named types
        if kind in ("spending", "income"):
            query = query.filter(
                Transaction.transaction_type == ("debit" if kind == "spending" else "credit"),
                func.coalesce(Transaction.category, "").notin_(MOVEMENT_TYPE_VALUES))
        else:
            query = query.filter(Transaction.category == kind)
    if tag:
        clean_tag = tag.strip().lstrip("#")
        query = query.filter(Transaction.tags.any(Tag.name.ilike(clean_tag)))
    if needs_review is not None:
        query = query.filter(Transaction.needs_review == needs_review)
    if search:
        s = f"%{search}%"
        query = query.filter(
            # a person's chosen name finds entries under their bank name
            (func.lower(Transaction.merchant_clean).in_(people.spellings_matching(db, search))) |
            (Transaction.merchant_raw.ilike(s)) |
            (Transaction.merchant_clean.ilike(s)) |
            (Transaction.issuer.ilike(s)) |
            (Transaction.category.ilike(s)) |
            (Transaction.notes.ilike(s))
        )

    if merchant:
        query = query.filter(merchant_is(merchant))

    if payee:
        names = people.merchant_names(db)
        if payee == "unmarked":
            query = query.filter(func.coalesce(Transaction.merchant_clean, "").notin_(list(names)))
        else:
            wanted = "business" if payee == "businesses" else "person"
            query = query.filter(Transaction.merchant_clean.in_([m for m, (_, k) in names.items() if k == wanted]))

    return query


@router.get("", response_model=List[TransactionResponse])
def list_transactions(
    issuer: Optional[str] = Query(None, description="Filter by card issuer, e.g. HDFC, ICICI"),
    card_last4: Optional[str] = Query(None, description="Filter by card last 4 digits"),
    transaction_type: Optional[str] = Query(None, description="debit | credit | surcharge_waiver"),
    category: Optional[str] = Query(None, description="Filter by category"),
    tag: Optional[str] = Query(None, description="Filter by tag name (e.g. Goa Trip)"),
    search: Optional[str] = Query(None, description="Search merchant or notes"),
    needs_review: Optional[bool] = Query(None, description="Filter by needs_review status"),
    start: Optional[date] = Query(None, alias="from"),
    end: Optional[date] = Query(None, alias="to"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    kind: Optional[str] = Query(None, description="spending | income | a type such as Repayments"),
    payee: Optional[str] = Query(None, pattern="^(people|businesses|unmarked)$"),
    merchant: Optional[str] = Query(None, description="Exactly this merchant, as named on Trends"),
    sort: str = Query("date", pattern="^(date|category|account|amount|name)$"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db)
):
    """
    Lists parsed transactions with optional filtering and pagination.
    """
    query = filtered_transactions(db, issuer, card_last4, transaction_type, category, tag,
                                  search, needs_review, start, end, kind, payee, merchant)
    # unnamed entries are shown as "Transaction", so they sort as that word
    shown = func.lower(func.coalesce(Transaction.merchant_clean, Transaction.merchant_raw, "Transaction"))
    if sort == "name":
        chosen = {bank: name.lower() for bank, (name, _) in people.merchant_names(db).items()}
        if chosen:
            shown = case(chosen, value=Transaction.merchant_clean, else_=shown)
    column = {
        "name": shown,
        "date": Transaction.transacted_at_utc,
        "category": func.lower(func.coalesce(Transaction.category, "")),
        "account": func.lower(func.coalesce(Transaction.issuer, "")),
        # the amount shown: the user's share of a split bill
        "amount": case((Transaction.is_split == True,
                        func.coalesce(Transaction.my_share_paise, Transaction.amount_paise)),
                       else_=Transaction.amount_paise),
    }[sort]
    # Sorted here, not in the page, so it covers entries not loaded yet. Ties: newest first.
    query = query.order_by(column.asc() if order == "asc" else column.desc(),
                           Transaction.transacted_at_utc.desc(), Transaction.id.desc())
    items = query.offset(offset).limit(limit).all()
    return [TransactionResponse.from_orm_model(t) for t in items]

@router.get("/totals")
def get_filtered_totals(
    issuer: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    tag: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    start: Optional[date] = Query(None, alias="from"),
    end: Optional[date] = Query(None, alias="to"),
    kind: Optional[str] = Query(None),
    payee: Optional[str] = Query(None),
    merchant: Optional[str] = Query(None),
    transaction_type: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    """Totals over everything the list filters match, not just the page on screen."""
    items = filtered_transactions(db, issuer=issuer, category=category, tag=tag,
                                  search=search, start=start, end=end, kind=kind, payee=payee, merchant=merchant,
                                  transaction_type=transaction_type).all()
    first = db.query(Transaction).filter(Transaction.status != "ignored") \
        .order_by(Transaction.transacted_at_utc.asc()).first()
    return {
        "count": len(items),
        "spent_inr": round(sum(spend_paise(t) for t in items if is_spend(t)) / 100.0, 2),
        "received_inr": round(sum(t.amount_paise for t in items if is_income(t)) / 100.0, 2),
        "first_date": ist_date(first).isoformat() if first else None,
    }


@router.get("/version")
def get_ledger_version(db: Session = Depends(get_db)):
    """A value that changes whenever the ledger does, so an open dashboard can refresh."""
    rows = db.query(
        Transaction.id, Transaction.amount_paise, Transaction.category, Transaction.status,
        Transaction.needs_review, Transaction.is_split, Transaction.notes
    ).order_by(Transaction.id).all()
    return {"version": hashlib.sha256(repr([tuple(r) for r in rows]).encode()).hexdigest()[:16]}

@router.get("/summary", response_model=SummaryStatsResponse)
@router.get("/stats/summary", response_model=SummaryStatsResponse)
def get_summary_stats(
    start: Optional[date] = Query(None, alias="from"),
    end: Optional[date] = Query(None, alias="to"),
    db: Session = Depends(get_db)
):
    """
    Returns high-density financial metrics, category breakdown, issuer breakdown, and trends.
    """
    from app.core.config import settings
    from sqlalchemy import func
    from collections import defaultdict

    every_txn = db.query(Transaction).filter(Transaction.status != "ignored").all()
    all_txns = apply_period(
        db.query(Transaction).filter(Transaction.status != "ignored"), start, end
    ).order_by(Transaction.transacted_at_utc.asc()).all()
    spend = [t for t in all_txns if is_spend(t)]

    total_spend_inr = round(sum(spend_paise(t) for t in spend) / 100.0, 2)
    income_inr = round(sum(t.amount_paise for t in all_txns if is_income(t)) / 100.0, 2)
    # Money owed back and open questions are not tied to the period on screen
    net_receivables_inr = people.totals(db)["owed_to_me_paise"] / 100.0
    unreviewed_count = sum(1 for t in every_txn if t.needs_review)

    movements = []
    for name in NON_SPEND_CATEGORIES:
        out = [t for t in all_txns if t.category == name and t.transaction_type == "debit"]
        if out:
            movements.append(CategoryStat(
                category=name, amount_inr=round(sum(t.amount_paise for t in out) / 100.0, 2),
                percentage=0.0, count=len(out)))

    # Category breakdown
    cat_amounts = defaultdict(float)
    cat_counts = defaultdict(int)
    for t in spend:
        cat_name = t.category or "Uncategorized"
        cat_amounts[cat_name] += spend_paise(t) / 100.0
        cat_counts[cat_name] += 1

    category_breakdown = []
    for cat_name, amt in sorted(cat_amounts.items(), key=lambda x: x[1], reverse=True):
        pct = round((amt / total_spend_inr * 100.0), 1) if total_spend_inr > 0 else 0.0
        category_breakdown.append(CategoryStat(
            category=cat_name,
            amount_inr=round(amt, 2),
            percentage=pct,
            count=cat_counts[cat_name]
        ))

    # Issuer breakdown
    iss_amounts = defaultdict(float)
    iss_counts = defaultdict(int)
    for t in spend:
        iss_name = t.issuer or "Other"
        iss_amounts[iss_name] += spend_paise(t) / 100.0
        iss_counts[iss_name] += 1

    issuer_breakdown = []
    for iss_name, amt in sorted(iss_amounts.items(), key=lambda x: x[1], reverse=True):
        issuer_breakdown.append(IssuerStat(
            issuer=iss_name,
            amount_inr=round(amt, 2),
            count=iss_counts[iss_name]
        ))

    # Daily trends (last 30 days)
    daily_amounts = defaultdict(float)
    for t in spend:
        daily_amounts[ist_date(t).strftime("%b %d")] += spend_paise(t) / 100.0

    daily_trends = [
        DailyTrendStat(date=d, amount_inr=round(a, 2))
        for d, a in list(daily_amounts.items())[-14:]
    ]

    return SummaryStatsResponse(
        app_title=settings.PROJECT_NAME,
        total_spend_inr=total_spend_inr,
        net_receivables_inr=net_receivables_inr,
        i_owe_inr=people.totals(db)["i_owe_paise"] / 100.0,
        total_transactions_count=len(all_txns),
        unreviewed_count=unreviewed_count,
        category_breakdown=category_breakdown,
        issuer_breakdown=issuer_breakdown,
        daily_trends=daily_trends,
        income_inr=income_inr,
        movements=movements
    )

def _csv_text(value: Optional[str]) -> str:
    """Stops a spreadsheet running text that starts like a formula."""
    value = value or ""
    return f"'{value}" if value[:1] in ("=", "+", "-", "@") else value

@router.get("/export/csv")
def export_transactions_csv(
    category: Optional[str] = Query(None),
    issuer: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    """
    Exports parsed transactions as a downloadable CSV file.
    """
    query = db.query(Transaction).filter(Transaction.status != "ignored")
    if category:
        query = query.filter(Transaction.category == category)
    if issuer:
        query = query.filter(Transaction.issuer.ilike(f"%{issuer}%"))

    items = query.order_by(Transaction.transacted_at_utc.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Transaction ID", "Date (UTC)", "Merchant Clean", "Merchant Raw",
        "Category", "Issuer", "Card Type", "Card Last4",
        "Transaction Type", "Amount (INR)", "Status"
    ])

    for t in items:
        writer.writerow([
            t.id,
            t.transacted_at_utc.isoformat() if t.transacted_at_utc else "",
            _csv_text(t.merchant_clean),
            _csv_text(t.merchant_raw),
            _csv_text(t.category or "Uncategorized"),
            _csv_text(t.issuer),
            t.card_type,
            t.card_last4 or "",
            t.transaction_type,
            f"{(t.amount_paise / 100.0):.2f}",
            t.status
        ])

    output.seek(0)
    filename = f"Passbook_Export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

class UpdateNotesRequest(BaseModel):
    notes: Optional[str] = None

@router.get("/debug/notes", response_model=List[TransactionResponse])
def list_transactions_with_notes(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db)
):
    """
    Retrieves transactions with developer notes for parsing and classification tuning.
    """
    txns = db.query(Transaction).filter(
        Transaction.notes.isnot(None),
        Transaction.notes != ""
    ).order_by(Transaction.transacted_at_utc.desc()).limit(limit).all()
    return [TransactionResponse.from_orm_model(t) for t in txns]

@router.put("/{txn_id}/notes", response_model=TransactionResponse)
@router.post("/{txn_id}/notes", response_model=TransactionResponse)
def update_transaction_notes(
    txn_id: int,
    payload: UpdateNotesRequest,
    db: Session = Depends(get_db)
):
    """
    Save developer / user feedback notes to fine-tune parsing and classification algorithms.
    """
    txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")
    txn.notes = payload.notes.strip() if (payload.notes and payload.notes.strip()) else None
    db.commit()
    db.refresh(txn)
    return TransactionResponse.from_orm_model(txn)

@router.get("/{txn_id}", response_model=TransactionResponse)
def get_transaction(txn_id: int, db: Session = Depends(get_db)):
    """
    Retrieves a single parsed transaction by ID.
    """
    txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
    if not txn:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transaction with id {txn_id} not found"
        )
    return TransactionResponse.from_orm_model(txn)

class SplitRequest(BaseModel):
    my_share_inr: rupees("Your share", zero_ok=True)
    ratio_label: Optional[str] = None  # 1/2 | 1/3 | 1/4 | custom

@router.post("/{txn_id}/split", response_model=TransactionResponse)
def split_transaction(
    txn_id: int,
    payload: SplitRequest,
    db: Session = Depends(get_db)
):
    """
    Marks a transaction as split, setting your share and calculating reimbursable group outflow.
    """
    txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
    if not txn:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transaction {txn_id} not found"
        )

    try:
        people.split_bill(db, txn, int(round(payload.my_share_inr * 100)), [])
    except people.PeopleError as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    txn.split_ratio_label = payload.ratio_label or "custom"

    db.commit()
    db.refresh(txn)
    return TransactionResponse.from_orm_model(txn)

@router.post("/{txn_id}/unsplit", response_model=TransactionResponse)
def unsplit_transaction(
    txn_id: int,
    db: Session = Depends(get_db)
):
    """
    Resets a transaction back to 100% personal expense.
    """
    txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
    if not txn:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transaction {txn_id} not found"
        )

    people.not_shared(db, txn)

    db.commit()
    db.refresh(txn)
    return TransactionResponse.from_orm_model(txn)

class RepaymentRequest(BaseModel):
    person_id: Optional[int] = None  # who the user was shown and agreed to


@router.post("/{txn_id}/repayment", response_model=TransactionResponse)
def mark_transaction_as_repayment(
    txn_id: int,
    payload: Optional[RepaymentRequest] = None,
    db: Session = Depends(get_db)
):
    """
    Marks money to or from a friend as a repayment and moves that person's balance.
    Without person_id only an exact name is booked: a shared first name is refused.
    """
    txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
    if not txn:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transaction {txn_id} not found"
        )
    
    from app.parser.normalizer import extract_counterparty
    cp = txn.merchant_clean or (extract_counterparty(txn.raw_message.body) if txn.raw_message else None) or "Friend"
    if not txn.merchant_clean:
        txn.merchant_clean = cp

    if people.is_linked(db, txn.id):
        return TransactionResponse.from_orm_model(txn)  # a second tap
    if payload and payload.person_id:
        person, confirmed = db.get(Person, payload.person_id), True
        if not person or person.kind == "business":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such person")
    else:
        person, confirmed = people.open_person_for(db, txn, cp)
    if person and not confirmed:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"The bank says {cp}. Confirm that this is {person.name} first.")
    if person:
        people.record_payment(db, person, txn)
    elif txn.transaction_type == "credit":
        txn.category = "Repayments"
        txn.needs_review = False
        txn.review_source = "user_repayment"
        txn.reviewed_at_utc = datetime.utcnow()
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="You don't owe this person anything")
    note_msg = f"Repayment from {cp}" if txn.transaction_type == "credit" else f"Repayment to {cp}"
    txn.notes = f"{txn.notes} | {note_msg}" if txn.notes else note_msg
    txn.updated_at_utc = datetime.utcnow()

    db.commit()
    db.refresh(txn)
    return TransactionResponse.from_orm_model(txn)

@router.post("/{txn_id}/dismiss_repayment", response_model=TransactionResponse)
def dismiss_transaction_repayment(
    txn_id: int,
    db: Session = Depends(get_db)
):
    """
    Dismisses the repayment prompt, keeping the transaction as a standard personal transfer.
    """
    txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
    if not txn:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transaction {txn_id} not found"
        )

    txn.needs_review = False
    txn.review_source = "user_dismissed_repayment"
    txn.reviewed_at_utc = datetime.utcnow()
    txn.updated_at_utc = datetime.utcnow()

    db.commit()
    db.refresh(txn)
    return TransactionResponse.from_orm_model(txn)

class TagAttachRequest(BaseModel):
    tag_name: Optional[str] = None
    tag_id: Optional[int] = None
    color: Optional[str] = None
    icon: Optional[str] = None

@router.post("/{txn_id}/tags", response_model=TransactionResponse)
def attach_tag_to_transaction_endpoint(
    txn_id: int,
    payload: TagAttachRequest,
    db: Session = Depends(get_db)
):
    """
    Attaches a tag to a transaction by name or ID.
    """
    from app.services.tag_service import attach_tag_to_transaction
    from typing import Union
    identifier: Union[int, str, None] = payload.tag_id if payload.tag_id is not None else payload.tag_name
    if not identifier:
        raise HTTPException(status_code=400, detail="tag_name or tag_id is required")
    try:
        attach_tag_to_transaction(db, txn_id=txn_id, tag_name_or_id=identifier, color=payload.color, icon=payload.icon)
        txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
        return TransactionResponse.from_orm_model(txn)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

@router.delete("/{txn_id}/tags/{tag_name_or_id}", response_model=TransactionResponse)
def detach_tag_from_transaction_endpoint(
    txn_id: int,
    tag_name_or_id: str,
    db: Session = Depends(get_db)
):
    """
    Removes a tag from a transaction and records an exclusion so auto-tagging will not re-add it.
    """
    from app.services.tag_service import detach_tag_from_transaction
    from typing import Union
    identifier: Union[int, str] = int(tag_name_or_id) if tag_name_or_id.isdigit() else tag_name_or_id
    try:
        detach_tag_from_transaction(db, txn_id=txn_id, tag_name_or_id=identifier)
        txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
        return TransactionResponse.from_orm_model(txn)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
