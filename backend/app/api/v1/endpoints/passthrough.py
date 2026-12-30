from datetime import date, datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.passthrough import PassItem, PassReturn
from app.models.transaction import Transaction
from app.services import passthrough as svc
from app.services.spend import IST

router = APIRouter()


class Earlier(BaseModel):
    amount_inr: float
    note: str = ""
    day: Optional[date] = None


class Receipt(BaseModel):
    item_ids: List[int] = []


class WriteOff(BaseModel):
    category: str = "Other"


@router.post("")
def list_waiting(db: Session = Depends(get_db)):
    """A POST because it brings the list up to date first: a link must not be able to."""
    rows = svc.waiting(db)
    return {
        "waiting_inr": sum(left for _, left in rows) / 100.0,
        "items": [{
            "id": i.id, "amount_inr": i.amount_paise / 100.0, "left_inr": left / 100.0,
            "note": i.note or "Unnamed payment", "date": (i.paid_at_utc + IST).date().isoformat(),
            "txn_id": i.txn_id,
        } for i, left in rows],
    }


@router.post("/earlier")
def add_earlier(payload: Earlier, db: Session = Depends(get_db)):
    if payload.amount_inr <= 0:
        raise HTTPException(422, "The amount must be more than zero")
    when = datetime.combine(payload.day, datetime.min.time()) + timedelta(hours=12) - IST \
        if payload.day else datetime.utcnow()
    db.add(PassItem(amount_paise=int(round(payload.amount_inr * 100)),
                    note=payload.note.strip()[:256] or None, paid_at_utc=when))
    db.commit()
    return list_waiting(db)


@router.post("/receipts/{txn_id}")
def receipt(txn_id: int, payload: Receipt, db: Session = Depends(get_db)):
    txn = db.get(Transaction, txn_id)
    if not txn:
        raise HTTPException(404, "Transaction not found")
    try:
        svc.sync(db)
        svc.receive(db, txn, payload.item_ids)
    except svc.PassError as error:
        db.rollback()
        raise HTTPException(422, str(error))
    return list_waiting(db)


@router.post("/{item_id}/write-off")
def write_off(item_id: int, payload: WriteOff, db: Session = Depends(get_db)):
    item = db.get(PassItem, item_id)
    if not item:
        raise HTTPException(404, "Not found")
    try:
        svc.write_off(db, item, payload.category)
    except svc.PassError as error:
        db.rollback()
        raise HTTPException(422, str(error))
    return list_waiting(db)


@router.delete("/{item_id}")
def remove_earlier(item_id: int, db: Session = Depends(get_db)):
    """Takes back a payment typed in by hand."""
    item = db.get(PassItem, item_id)
    if not item or item.txn_id:
        raise HTTPException(422, "Change the payment's type to remove it from this list")
    db.query(PassReturn).filter(PassReturn.item_id == item.id).delete()
    db.delete(item)
    db.commit()
    return list_waiting(db)
