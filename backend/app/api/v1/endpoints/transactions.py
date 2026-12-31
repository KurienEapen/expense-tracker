import hashlib
from datetime import date, timedelta, timezone
from datetime import datetime
from typing import List, Optional, Literal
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
from app.services.payee import guess_kind, guesses
from app.services import people
from app.services.people import open_person_for
from app.services.set_aside import is_borrowed
from app.services.spend import IST, apply_period, has_time, ist_date, is_income, is_spend, merchant_is, spend_paise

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
    own_name: Optional[str] = None  # what the user called this one entry
    own_kind: Optional[str] = None
    category: Optional[str]
    transacted_at_utc: datetime
    has_time: bool = True  # False when only the day is known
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
    shown_kind: Optional[str] = None  # the same for the name on the row, which may be the entry's own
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
    from_set_aside: bool = False  # paid out of a set-aside account, so not counted again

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
                and not t.own_name  # already said to be something else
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
            own_name=t.own_name,
            own_kind=t.own_kind,
            category=t.category,
            transacted_at_utc=t.transacted_at_utc.replace(tzinfo=timezone.utc),
            has_time=has_time(t.transacted_at_utc),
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
            shown_kind=kind_shown(session, t, person.kind if person else guessed),
            kind_guessed=person.guessed if person else bool(guessed),
            needs_review=t.needs_review or is_repay_cand,
            location_lat=getattr(t, 'location_lat', None),
            location_lng=getattr(t, 'location_lng', None),
            location_name=getattr(t, 'location_name', None),
            location_address=getattr(t, 'location_address', None),
            raw_body=raw_body_text if raw_body_text else None,
            raw_sender=t.raw_message.sender if t.raw_message else None,
            notes=getattr(t, 'notes', None),
            from_set_aside=bool(t.fund_id) and t.transaction_type == "debit" and not is_borrowed(t),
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

def kind_shown(db: Session, txn: Transaction, payee_kind: Optional[str]) -> Optional[str]:
    """
    Person or business, for the name on the row. An entry's own name may be somebody else than
    the bank's (Rapido, paid to its driver), so what is known of that name comes first.
    """
    if not txn.own_name or not db:
        return payee_kind
    if txn.own_kind:
        return txn.own_kind
    known = people.person_for_spelling(db, txn.own_name)
    if known:
        return known.kind
    paid_on = {txn.card_type} if txn.transaction_type == "debit" else set()
    # Only "business" is worth guessing here: any few words look like a person's name
    return "business" if guess_kind(txn.own_name, paid_on, {txn.category}) == "business" else payee_kind


def shown_name(db: Session, txn: Transaction) -> Optional[str]:
    """The name on this entry's row; None when neither the bank nor the user gave one."""
    if txn.own_name:
        return txn.own_name
    bank = (txn.merchant_clean or "").strip()
    if bank.lower() in ("", "transaction"):
        return None
    return people.merchant_names(db).get(txn.merchant_clean, (bank, None))[0]


def shown_as(db: Session, name: str):
    """Everything whose row shows this name: typed for one entry, or any bank spelling it stands for."""
    key = name.strip().lower()
    names = people.merchant_names(db)
    spellings = [bank for bank, (shown, _) in names.items() if shown.lower() == key]
    renamed = [bank for bank, (shown, _) in names.items() if bank.strip().lower() == key and shown.lower() != key]
    own, clean = func.trim(func.coalesce(Transaction.own_name, "")), func.coalesce(Transaction.merchant_clean, "")
    return (func.lower(own) == key) | ((own == "") & (
        clean.in_(spellings) | ((func.lower(func.trim(clean)) == key) & clean.notin_(renamed))))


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
    named: Optional[str] = None,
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
            if kind == "spending":
                query = query.filter(Transaction.fund_id.is_(None))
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
            (Transaction.own_name.ilike(s)) |
            (Transaction.merchant_raw.ilike(s)) |
            (Transaction.merchant_clean.ilike(s)) |
            (Transaction.issuer.ilike(s)) |
            (Transaction.category.ilike(s)) |
            (Transaction.notes.ilike(s))
        )

    if merchant:
        query = query.filter(merchant_is(merchant))
    if named:
        query = query.filter(shown_as(db, named))

    if payee:
        names = people.merchant_names(db)
        wanted = {"businesses": "business", "people": "person"}.get(payee)
        if wanted:
            by_bank = Transaction.merchant_clean.in_([m for m, (_, k) in names.items() if k == wanted])
        else:
            by_bank = func.coalesce(Transaction.merchant_clean, "").notin_(list(names))
        own_named = [t.id for t in db.query(Transaction).filter(Transaction.own_name.isnot(None))
                     if kind_shown(db, t, names.get(t.merchant_clean, (None, None))[1]) == wanted]
        query = query.filter((Transaction.own_name.is_(None) & by_bank) | Transaction.id.in_(own_named))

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
    named: Optional[str] = Query(None, description="Everything shown under this name"),
    sort: str = Query("date", pattern="^(date|category|account|amount|name)$"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db)
):
    """
    Lists parsed transactions with optional filtering and pagination.
    """
    query = filtered_transactions(db, issuer, card_last4, transaction_type, category, tag,
                                  search, needs_review, start, end, kind, payee, merchant, named)
    # unnamed entries are shown as "Transaction", so they sort as that word
    shown = func.lower(func.coalesce(Transaction.merchant_clean, Transaction.merchant_raw, "Transaction"))
    if sort == "name":
        chosen = {bank: name.lower() for bank, (name, _) in people.merchant_names(db).items()}
        if chosen:
            shown = case(chosen, value=Transaction.merchant_clean, else_=shown)
        shown = func.coalesce(func.lower(Transaction.own_name), shown)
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
    named: Optional[str] = Query(None),
    transaction_type: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    """Totals over everything the list filters match, not just the page on screen."""
    items = filtered_transactions(db, issuer=issuer, category=category, tag=tag,
                                  search=search, start=start, end=end, kind=kind, payee=payee, merchant=merchant, named=named,
                                  transaction_type=transaction_type).all()
    first = db.query(Transaction).filter(Transaction.status != "ignored") \
        .order_by(Transaction.transacted_at_utc.asc()).first()
    return {
        "count": len(items),
        "spent_inr": round(sum(spend_paise(t) for t in items if is_spend(t)) / 100.0, 2),
        "received_inr": round(sum(t.amount_paise for t in items if is_income(t)) / 100.0, 2),
        "first_date": ist_date(first).isoformat() if first else None,
    }


@router.get("/names")
def list_own_names(db: Session = Depends(get_db)):
    """Names to offer when naming one entry: those typed before, newest first, then businesses."""
    typed = [n for n, _ in db.query(Transaction.own_name, func.max(Transaction.transacted_at_utc)).filter(
        Transaction.own_name.isnot(None), Transaction.status != "ignored"
    ).group_by(Transaction.own_name).order_by(func.max(Transaction.transacted_at_utc).desc())]
    known = [n for n, in db.query(Person.name).filter(Person.kind == "business").order_by(Person.name)]
    found = {}
    for name in typed + known:
        found.setdefault(name.lower(), name)
    return list(found.values())


@router.get("/names/category")
def get_category_for_name(name: str = Query(..., max_length=80), db: Session = Depends(get_db)):
    from app.categorizer.service import category_for_name
    return {"category": category_for_name(db, name)}


@router.get("/version")
def get_ledger_version(db: Session = Depends(get_db)):
    """A value that changes whenever the ledger does, so an open dashboard can refresh."""
    rows = db.query(
        Transaction.id, Transaction.amount_paise, Transaction.category, Transaction.status,
        Transaction.needs_review, Transaction.is_split, Transaction.notes, Transaction.fund_id, Transaction.own_name,
        Transaction.own_kind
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
        "Transaction Type", "Amount (INR)", "Status", "From set-aside",
        "Own Name", "Note"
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
            t.status,
            "yes" if t.fund_id and t.transaction_type == "debit" and not is_borrowed(t) else "",
            _csv_text(t.own_name),
            _csv_text(t.notes)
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

class DetailsRequest(BaseModel):
    """What is left out stays as it is; an empty one is cleared."""
    name: Optional[str] = None
    note: Optional[str] = None
    kind: Optional[Literal["person", "business"]] = None  # of this entry's own name

@router.put("/{txn_id}/details", response_model=TransactionResponse)
def update_details(txn_id: int, payload: DetailsRequest, db: Session = Depends(get_db)):
    """A name and a note for this one entry. The bank's own name and message are kept."""
    txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")
    name, note = " ".join((payload.name or "").split()), (payload.note or "").strip()
    if len(name) > 80:
        raise HTTPException(status_code=422, detail="Keep the name under 80 characters")
    if len(note) > 500:
        raise HTTPException(status_code=422, detail="Keep the note under 500 characters")
    if "name" in payload.model_fields_set:
        if (txn.own_name or "") != name:
            txn.own_kind = None  # it was said of the other name
        txn.own_name = name or None
    if "note" in payload.model_fields_set:
        txn.notes = note or None
    if payload.kind and txn.own_name:
        txn.own_kind = payload.kind
    db.commit()
    db.refresh(txn)
    response = TransactionResponse.from_orm_model(txn)
    if txn.needs_review:
        from app.categorizer.service import suggested_category
        response.suggested_category = suggested_category(db, txn)
    return response

class StandingRequest(BaseModel):
    on: bool


def _standing(txn_id: int, db: Session) -> Transaction:
    txn = db.query(Transaction).filter(Transaction.id == txn_id).first()
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return txn


@router.get("/{txn_id}/history")
def get_history(txn_id: int, db: Session = Depends(get_db)):
    """What went to and came from this name in the last 12 months, and the dates that covers."""
    name = shown_name(db, _standing(txn_id, db))
    if not name:
        return {"name": None}
    today = (datetime.utcnow() + IST).date()
    start = today.replace(year=today.year - 1, day=min(today.day, 28 if today.month == 2 else 31)) + timedelta(days=1)
    rows = filtered_transactions(db, start=start, end=today, named=name).with_entities(
        Transaction.transaction_type, func.count(), func.sum(Transaction.amount_paise)
    ).group_by(Transaction.transaction_type).all()
    out = {"paid": [0, 0], "received": [0, 0]}
    for kind, count, paise in rows:
        side = out["paid" if kind == "debit" else "received"]
        side[0], side[1] = side[0] + count, side[1] + paise
    return {"name": name, "from": start.isoformat(), "to": today.isoformat(),
            **{side: {"count": n, "amount_inr": paise / 100.0} for side, (n, paise) in out.items()}}


@router.get("/{txn_id}/standing")
def get_standing(txn_id: int, db: Session = Depends(get_db)):
    """Whether this is a standing instruction told apart by amount, and what is remembered for it."""
    from app.services import amount_rule
    txn = _standing(txn_id, db)
    if not amount_rule.fits(txn):
        return {"fits": False}
    rule = amount_rule.find(db, txn)
    return {"fits": True, "bank_text": txn.merchant_raw, "others": len(amount_rule.alike(db, txn)),
            "rule": {"name": rule.name, "category": rule.category} if rule else None}


@router.put("/{txn_id}/standing")
def set_standing(txn_id: int, payload: StandingRequest, db: Session = Depends(get_db)):
    """Uses this entry's name and category for every payment of the same standing instruction, or stops."""
    from app.services import amount_rule
    txn = _standing(txn_id, db)
    if not amount_rule.fits(txn):
        raise HTTPException(status_code=422, detail="This is not a standing instruction")
    if not payload.on:
        amount_rule.forget(db, txn)
        return {"changed": 0}
    if not txn.own_name and (txn.category or "Uncategorized") == "Uncategorized":
        raise HTTPException(status_code=422, detail="Give it a name or a category first")
    return {"changed": amount_rule.remember(db, txn)}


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
