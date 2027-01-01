from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.categorizer.catalog import normalize_category_name
from app.categorizer.money_movement import SET_ASIDE
from app.core.database import get_db
from app.models.pot import PotAccount, PotChange
from app.models.transaction import Transaction
from app.schemas.amounts import rupees
from app.services import pot as svc
from app.services import set_aside
from app.services.spend import IST, period_bounds

router = APIRouter()


class PotIn(BaseModel):
    issuer: str
    card_last4: str
    category: str = "Loans"
    kind: str = "shared"
    monthly_inr: Optional[rupees("The monthly amount")] = None
    balance_inr: Optional[rupees("The balance", zero_ok=True)] = None  # in it today, if given


class BalanceIn(BaseModel):
    """The real balance on a day. No amount means it is not tracked."""
    balance_inr: Optional[rupees("The balance", zero_ok=True)] = None
    on: Optional[date] = None


def _shown(db: Session, p: PotAccount) -> dict:
    shown = {"id": p.id, "issuer": p.issuer, "card_last4": p.card_last4, "category": p.category, "kind": p.kind,
             "changed": db.query(PotChange).filter(PotChange.pot_id == p.id).count()}
    if p.kind == set_aside.KIND:
        shown.update(set_aside.summary(db, p), monthly_inr=(p.monthly_paise or 0) / 100.0,
                     balance_inr=None if p.balance_paise is None else p.balance_paise / 100.0,
                     balance_on=(p.balance_at_utc + IST).date().isoformat() if p.balance_at_utc else None)
    else:
        shown.update(svc.summary(db, p))
    return shown


@router.get("")
def list_pots(db: Session = Depends(get_db)):
    accounts = db.query(Transaction.issuer, Transaction.card_last4, func.count()).filter(
        Transaction.card_type == "account", Transaction.card_last4.isnot(None),
        Transaction.status != "ignored").group_by(Transaction.issuer, Transaction.card_last4).all()
    return {
        "accounts": [{"issuer": i, "card_last4": l, "entries": n} for i, l, n in accounts],
        "pots": [_shown(db, p) for p in db.query(PotAccount).all()],
    }


@router.post("")
def add_pot(payload: PotIn, db: Session = Depends(get_db)):
    if payload.kind not in ("shared", set_aside.KIND):
        raise HTTPException(422, "Choose what the account is for")
    aside = payload.kind == set_aside.KIND
    if aside and not payload.monthly_inr:
        raise HTTPException(422, "Enter the amount you set aside each month")
    if db.query(PotAccount).filter_by(issuer=payload.issuer, card_last4=payload.card_last4).first():
        raise HTTPException(409, "This account is already set up")
    if not db.query(Transaction).filter_by(issuer=payload.issuer, card_last4=payload.card_last4).first():
        raise HTTPException(422, "No entries from that account yet")
    pot = PotAccount(issuer=payload.issuer, card_last4=payload.card_last4, kind=payload.kind,
                     monthly_paise=round(payload.monthly_inr * 100) if aside else None,
                     category=SET_ASIDE if aside else normalize_category_name(payload.category))
    if aside and payload.balance_inr is not None:
        pot.balance_paise, pot.balance_at_utc = round(payload.balance_inr * 100), datetime.utcnow()
    db.add(pot)
    db.commit()
    return {"id": pot.id, "changed": svc.apply_pots(db)}


@router.put("/{pot_id}/balance")
def set_balance(pot_id: int, payload: BalanceIn, db: Session = Depends(get_db)):
    pot = db.get(PotAccount, pot_id)
    if not pot or pot.kind != set_aside.KIND:
        raise HTTPException(404, "No such set-aside account")
    now = datetime.utcnow()
    today = (now + IST).date()
    on = payload.on or today
    if on > today:
        raise HTTPException(422, "The date can't be in the future")
    differs = None
    if payload.balance_inr is None:
        pot.balance_paise = pot.balance_at_utc = None
    else:
        balance = round(payload.balance_inr * 100)
        # Today's balance is the one right now; an earlier day's is the one it closed with
        at = now if on == today else period_bounds(on, on)[1] - datetime.resolution
        differs = set_aside.difference(db, pot, balance, at)
        pot.balance_paise, pot.balance_at_utc = balance, at
    db.commit()
    return {**_shown(db, pot), "difference_inr": None if differs is None else differs / 100.0}


@router.delete("/{pot_id}")
def delete_pot(pot_id: int, db: Session = Depends(get_db)):
    pot = db.get(PotAccount, pot_id)
    if not pot:
        raise HTTPException(404, "No such account rule")
    svc.remove_pot(db, pot)
    return {"status": "removed"}
