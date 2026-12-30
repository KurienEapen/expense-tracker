from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.categorizer.catalog import normalize_category_name
from app.core.database import get_db
from app.models.pot import PotAccount, PotChange
from app.models.transaction import Transaction
from app.services import pot as svc

router = APIRouter()


class PotIn(BaseModel):
    issuer: str
    card_last4: str
    category: str = "Loans"


@router.get("")
def list_pots(db: Session = Depends(get_db)):
    accounts = db.query(Transaction.issuer, Transaction.card_last4, func.count()).filter(
        Transaction.card_type == "account", Transaction.card_last4.isnot(None),
        Transaction.status != "ignored").group_by(Transaction.issuer, Transaction.card_last4).all()
    return {
        "accounts": [{"issuer": i, "card_last4": l, "entries": n} for i, l, n in accounts],
        "pots": [{
            "id": p.id, "issuer": p.issuer, "card_last4": p.card_last4, "category": p.category,
            "changed": db.query(PotChange).filter(PotChange.pot_id == p.id).count(),
        } for p in db.query(PotAccount).all()],
    }


@router.post("")
def add_pot(payload: PotIn, db: Session = Depends(get_db)):
    if db.query(PotAccount).filter_by(issuer=payload.issuer, card_last4=payload.card_last4).first():
        raise HTTPException(409, "This account is already set up")
    if not db.query(Transaction).filter_by(issuer=payload.issuer, card_last4=payload.card_last4).first():
        raise HTTPException(422, "No entries from that account yet")
    pot = PotAccount(issuer=payload.issuer, card_last4=payload.card_last4,
                     category=normalize_category_name(payload.category))
    db.add(pot)
    db.commit()
    return {"id": pot.id, "changed": svc.apply_pots(db)}


@router.delete("/{pot_id}")
def delete_pot(pot_id: int, db: Session = Depends(get_db)):
    pot = db.get(PotAccount, pot_id)
    if not pot:
        raise HTTPException(404, "No such account rule")
    svc.remove_pot(db, pot)
    return {"status": "removed"}
