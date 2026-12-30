import json
from datetime import datetime, timedelta
from typing import Optional, List
from fastapi import APIRouter, Depends, status, Query
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.api.deps import authenticate_device
from app.models.device import Device
from app.models.raw_message import STATEMENT_ROW, RawMessage
from app.models.transaction import Transaction
from pydantic import BaseModel
from app.schemas.amounts import rupees
from app.schemas.ingest import IngestPayload, IngestResponse
from app.core.security import compute_idempotency_key
from app.core.config import settings
from app.categorizer.money_movement import NON_SPEND_CATEGORIES, is_bank_credit
from app.parser.normalizer import extract_counterparty, is_self_account_transfer
from app.services.people import open_person_for, should_ask_split
from app.parser.dedup import find_recapture
from app.parser.reparse import reparse_raw_message

router = APIRouter()

@router.post("/ingest", response_model=IngestResponse, status_code=status.HTTP_200_OK)
def ingest_message(
    payload: IngestPayload,
    db: Session = Depends(get_db),
    device: Device = Depends(authenticate_device)
):
    # 0. Enforce data collection cutoff date (ignore everything before it)
    received_utc = datetime.utcfromtimestamp(payload.received_at_ms / 1000.0)
    cutoff = datetime.fromisoformat(settings.DATA_COLLECTION_START_DATE)
    if received_utc < cutoff:
        return IngestResponse(
            status="ignored",
            message=f"Message timestamp {received_utc.isoformat()} is prior to data collection cutoff ({settings.DATA_COLLECTION_START_DATE})"
        )

    # 1. Is this a second copy of a message already stored? The client's idempotency_key
    # is not trusted for this: installed app builds bucket it into 5-minute windows,
    # which makes two identical purchases close together look like one.
    existing = find_recapture(db, payload.sender, payload.body, payload.received_at_ms)
    if existing:
        return IngestResponse(
            status="duplicate",
            raw_id=existing.id,
            message="This message was already stored"
        )

    idempotency_key = compute_idempotency_key(
        sender=payload.sender,
        body=payload.body,
        received_at_ms=payload.received_at_ms
    )
    
    # 3. Serialize location if provided
    location_json = json.dumps(payload.location.model_dump()) if payload.location else None
    
    # 4. Construct and persist RawMessage
    raw_message = RawMessage(
        idempotency_key=idempotency_key,
        source=payload.source,
        sender=payload.sender,
        app_package=payload.app_package,
        body=payload.body,
        received_at_ms=payload.received_at_ms,
        received_at_utc=received_utc,
        device_tz=payload.device_tz,
        location_json=location_json,
        ocr_confidence=payload.ocr_confidence,
        device_id=device.id,
        app_version=payload.app_version,
        ingested_at_utc=datetime.utcnow()
    )
    
    db.add(raw_message)
    db.commit()
    db.refresh(raw_message)

    # 5. Automatically parse message into Transaction record
    txn = reparse_raw_message(db, raw_message)

    # A second report of a known transaction: stay silent so the phone does not prompt twice
    if txn and txn.raw_message_id != raw_message.id:
        return IngestResponse(
            status="duplicate",
            raw_id=raw_message.id,
            message=f"Stored, and merged into existing transaction #{txn.id}"
        )

    # A recent payment of ₹350 or more stays "pending" until the user says who shared it
    is_split_candidate = bool(txn) and should_ask_split(db, txn)
    if is_split_candidate and txn.split_state is None \
            and txn.transacted_at_utc >= datetime.utcnow() - timedelta(days=3):
        txn.split_state = "pending"
        db.commit()

    # Money moving to or from someone who has an open balance may settle it
    is_repayment_candidate = False
    settles = None
    counterparty = None
    if txn and txn.category not in NON_SPEND_CATEGORIES and not is_bank_credit(raw_message.body, txn.transaction_type):
        cp = extract_counterparty(raw_message.body) or txn.merchant_clean
        if cp and not is_self_account_transfer(cp, raw_message.body):
            settles, _ = open_person_for(db, txn, cp)
        if settles:
            is_repayment_candidate = True
            is_split_candidate = False
            counterparty = cp
            txn.split_state = None
            if not txn.merchant_clean:
                txn.merchant_clean = cp
            db.commit()

    # Ask about a new merchant once: while one question is open, stay quiet about the rest
    ask = txn.needs_review if txn else False
    if ask and txn.merchant_clean and not is_repayment_candidate:
        ask = not db.query(Transaction).filter(
            Transaction.id != txn.id,
            Transaction.needs_review == True,
            Transaction.merchant_clean == txn.merchant_clean,
        ).first()

    return IngestResponse(
        status="stored",
        raw_id=raw_message.id,
        parsed_transaction_id=txn.id if txn else None,
        needs_review=ask,
        is_split_candidate=is_split_candidate,
        is_repayment_candidate=is_repayment_candidate,
        repayment_person_id=settles.id if settles else None,
        repayment_person_name=settles.name if settles else None,
        counterparty=counterparty,
        transaction_type=txn.transaction_type if txn else None,
        merchant=txn.merchant_clean if txn else None,
        amount_inr=(txn.amount_paise / 100.0) if txn else None,
        category=txn.category if txn else None,
        location_name=txn.location_name if txn else None,
        message="Successfully ingested and parsed raw message"
    )

class ConvertRawRequest(BaseModel):
    amount_inr: rupees()
    merchant: str
    category: str
    transaction_type: str = "debit"

@router.post("/ingest/convert-raw/{raw_id}", response_model=IngestResponse)
@router.post("/convert-raw/{raw_id}", response_model=IngestResponse)
def convert_raw_to_transaction(
    raw_id: int,
    payload: ConvertRawRequest,
    db: Session = Depends(get_db)
):
    """
    Manually converts an unparsed or missed RawMessage into a full Transaction record
    from the Android Companion App or Web Dashboard, and creates a long-term merchant rule
    so all future messages from this sender/merchant are automatically recognized.
    """
    from fastapi import HTTPException
    from app.models.merchant_rule import MerchantRule

    raw = db.query(RawMessage).filter(RawMessage.id == raw_id).first()
    if not raw:
        raise HTTPException(status_code=404, detail=f"RawMessage #{raw_id} not found")

    amount_paise = int(round(payload.amount_inr * 100))
    merchant_clean = payload.merchant.strip()
    category = payload.category.strip()
    if not merchant_clean:
        raise HTTPException(status_code=422, detail="Enter who was paid")
    if not category:
        raise HTTPException(status_code=422, detail="Choose a category")
    if payload.transaction_type not in ("debit", "credit"):
        raise HTTPException(status_code=422, detail="Choose whether the money was paid (debit) or received (credit)")

    txn = db.query(Transaction).filter(Transaction.raw_message_id == raw.id).first()
    if not txn:
        txn = Transaction(
            raw_message_id=raw.id,
            source=raw.source,
            issuer=raw.sender,
            card_type="debit" if payload.transaction_type == "debit" else "credit",
            card_last4=None,
            transaction_type=payload.transaction_type,
            amount_paise=amount_paise,
            currency="INR",
            merchant_raw=merchant_clean,
            merchant_clean=merchant_clean,
            category=category,
            transacted_at_utc=raw.received_at_utc,
            parsed_by_template_id="manual_conversion",
            parser_confidence=1.0,
            status="settled",
            needs_review=False,
            review_source="user_converted",
            reviewed_at_utc=datetime.utcnow()
        )
        db.add(txn)
    else:
        txn.merchant_raw = merchant_clean
        txn.merchant_clean = merchant_clean
        txn.amount_paise = amount_paise
        txn.category = category
        txn.needs_review = False
        txn.review_source = "user_converted"

    # Converting by hand says this was a payment of its own, so drop any merge link
    raw.merged_into_txn_id = None

    pattern = merchant_clean.lower()
    existing_rule = db.query(MerchantRule).filter(MerchantRule.pattern == pattern).first()
    if not existing_rule:
        new_rule = MerchantRule(
            pattern=pattern,
            category=category,
            is_user_defined=True,
            confidence=1.0,
            created_at_utc=datetime.utcnow()
        )
        db.add(new_rule)

    from app.services.tag_service import auto_tag_transaction
    auto_tag_transaction(db, txn)

    db.commit()
    db.refresh(txn)

    return IngestResponse(
        status="stored",
        raw_id=raw.id,
        parsed_transaction_id=txn.id,
        needs_review=False,
        merchant=txn.merchant_clean,
        amount_inr=txn.amount_paise / 100.0,
        category=txn.category,
        message=f"Successfully converted SMS into transaction and learned rule for '{merchant_clean}'"
    )

class RawMessageResponse(BaseModel):
    id: int
    sender: str
    body: str
    source: str
    received_at_ms: int
    is_parsed: bool
    transaction_id: Optional[int] = None

@router.get("/ingest/raw-messages", response_model=List[RawMessageResponse])
@router.get("/raw-messages", response_model=List[RawMessageResponse])
def list_raw_messages(
    unparsed_only: bool = Query(False, description="Filter only unparsed/ignored raw messages"),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db)
):
    """
    Returns list of stored raw SMS messages with parsing status.
    Allows inspection and 1-tap conversion of ignored or unparsed messages.
    """
    from app.models.transaction import Transaction

    # Imported statement rows are not messages, and would crowd out the ones that need attention
    query = db.query(RawMessage).filter(
        RawMessage.app_package.is_distinct_from(STATEMENT_ROW)).order_by(RawMessage.id.desc())
    raw_list = query.limit(limit * 2).all()

    raw_ids = [r.id for r in raw_list]
    txns = db.query(Transaction.id, Transaction.raw_message_id).filter(Transaction.raw_message_id.in_(raw_ids)).all()
    txn_map = {t.raw_message_id: t.id for t in txns}

    results = []
    for r in raw_list:
        txn_id = txn_map.get(r.id) or r.merged_into_txn_id
        is_parsed = (txn_id is not None)
        if unparsed_only and is_parsed:
            continue
        results.append(
            RawMessageResponse(
                id=r.id,
                sender=r.sender,
                body=r.body,
                source=r.source,
                received_at_ms=r.received_at_ms,
                is_parsed=is_parsed,
                transaction_id=txn_id
            )
        )
        if len(results) >= limit:
            break
    return results


