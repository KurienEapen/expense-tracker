from datetime import date, datetime, time, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.people import BalanceEntry, MergeLog, Person
from app.models.transaction import Transaction
from app.schemas.amounts import rupees
from app.services import category as categories
from app.services import people as svc
from app.services import screenshot
from app.services.spend import IST, day_at

router = APIRouter()


class Share(BaseModel):
    person_id: Optional[int] = None
    name: str = ""
    amount_inr: rupees("Each person's share")
    paid: Optional[bool] = None


class SplitIn(BaseModel):
    my_share_inr: rupees("Your share", zero_ok=True)  # 0: paid for everyone else
    people: List[Share] = []
    carried: bool = True  # an older bill's shares are already in the carried-over balances
    category: Optional[str] = None


class JustMeIn(BaseModel):
    category: Optional[str] = None


class FriendPaidIn(BaseModel):
    person_id: Optional[int] = None
    name: str = ""
    my_share_inr: rupees("Your share")
    title: str = "Paid by a friend"
    category: str = "Food & Dining"
    day: Optional[date] = None
    at: Optional[time] = None  # in India; left out when it isn't known


class PaymentIn(BaseModel):
    """Either a bank entry, or cash."""
    txn_id: Optional[int] = None
    amount_inr: Optional[rupees()] = None
    received: bool = True


class OpeningIn(BaseModel):
    person_id: Optional[int] = None
    name: str = ""
    amount_inr: rupees()
    they_owe_me: bool = True
    note: str = ""


class NameIn(BaseModel):
    name: str


def _paise(inr: float) -> int:
    return int(round(inr * 100))


def _txn(db: Session, txn_id: int) -> Transaction:
    txn = db.get(Transaction, txn_id)
    if not txn:
        raise HTTPException(404, f"Transaction {txn_id} not found")
    return txn


def _person(db: Session, person_id: int) -> Person:
    person = db.get(Person, person_id)
    if not person:
        raise HTTPException(404, "No such person")
    return person


def _commit(db: Session, change) -> None:
    try:
        change()
        db.commit()
    except svc.PeopleError as error:
        db.rollback()
        raise HTTPException(422, str(error))


def _day(moment: datetime) -> str:
    return (moment + IST).date().isoformat()


def _person_out(person: Person) -> dict:
    return {
        "id": person.id,
        "name": person.name,
        "kind": person.kind,
        "guessed": person.guessed,
        "default_category": person.default_category,
        "aliases": [a.alias for a in person.aliases],
        "balance_inr": svc.balance(person) / 100.0,
        "entries": [{
            "id": e.id, "kind": e.kind, "amount_inr": e.amount_paise / 100.0,
            "txn_id": e.txn_id, "note": e.note, "date": _day(e.happened_at_utc),
        } for e in reversed(person.entries)],
    }


def _bill_out(db: Session, txn: Transaction) -> dict:
    shares = db.query(BalanceEntry, Person).join(Person, Person.id == BalanceEntry.person_id).filter(
        BalanceEntry.txn_id == txn.id, BalanceEntry.kind == "share").all()
    return {
        "txn_id": txn.id,
        "amount_inr": txn.amount_paise / 100.0,
        "merchant": txn.own_name or txn.merchant_clean or txn.merchant_raw or "Payment",
        "date": _day(txn.transacted_at_utc),
        "category": txn.category,
        "account": txn.issuer,
        "split_state": txn.split_state,
        "my_share_inr": None if txn.my_share_paise is None else txn.my_share_paise / 100.0,
        "unassigned_inr": svc.unassigned_paise(db, txn) / 100.0,
        "people": [{"person_id": p.id, "name": p.name, "amount_inr": e.amount_paise / 100.0}
                   for e, p in shares],
    }


@router.get("/people")
def list_people(db: Session = Depends(get_db)):
    # Saved guesses join the Owed page only once money is owed or was settled there
    people = sorted([p for p in db.query(Person).filter(Person.kind != "business") if not p.guessed or p.entries], key=lambda p: (-abs(svc.balance(p)), p.name.lower()))
    unnamed = db.query(Transaction).filter(
        Transaction.is_split == True, Transaction.status != "ignored",
        Transaction.transaction_type == "debit").order_by(Transaction.transacted_at_utc.desc()).all()
    return {
        **{k.replace("_paise", "_inr"): v / 100.0 for k, v in svc.totals(db).items()},
        "people": [_person_out(p) for p in people],
        "unassigned_bills": [_bill_out(db, t) for t in unnamed if svc.unassigned_paise(db, t) > 0],
    }


class NameEdit(BaseModel):
    name: Optional[str] = None
    kind: Optional[str] = None
    default_category: Optional[str] = None


class NewName(BaseModel):
    name: str
    kind: str = "person"


@router.get("/names")
def list_names(db: Session = Depends(get_db)):
    """Everyone and every business with a chosen name."""
    counts = {}
    bank = svc.merchant_names(db)  # chosen and guessed; only chosen names are listed
    for merchant, in db.query(Transaction.merchant_clean).filter(Transaction.status != "ignored"):
        if merchant in bank:
            counts[bank[merchant][0]] = counts.get(bank[merchant][0], 0) + 1  # keyed by shown name
    return [{**{k: v for k, v in _person_out(p).items() if k != "entries"}, "payments": counts.get(p.name, 0)}
            for p in sorted(db.query(Person).all(), key=lambda p: p.name.lower())]


@router.post("/names")
def add_name(payload: NewName, db: Session = Depends(get_db)):
    result = {}

    def change():
        name = " ".join(payload.name.split())
        holder = svc.person_for_spelling(db, name)
        if holder:
            result["entry"] = holder
            return
        if not svc.norm(name):
            raise svc.PeopleError("A name is required")
        entry = Person(name=name)
        db.add(entry)
        db.flush()
        svc.set_kind(entry, payload.kind)
        result["entry"] = entry

    _commit(db, change)
    return _person_out(result["entry"])


@router.post("/names/{name_id}")
def edit_name(name_id: int, payload: NameEdit, db: Session = Depends(get_db)):
    entry = _person(db, name_id)

    def change():
        if payload.name is not None and payload.name != entry.name:
            svc.rename(db, entry, payload.name)
        if payload.kind is not None:
            svc.set_kind(entry, payload.kind)
        if payload.default_category is not None:
            entry.default_category = (payload.default_category or None) if entry.kind == "business" else None

    _commit(db, change)
    db.refresh(entry)
    return _person_out(entry)


@router.post("/people")
def add_person(payload: NameIn, db: Session = Depends(get_db)):
    result = {}
    _commit(db, lambda: result.update(person=svc.resolve_person(db, None, payload.name)))
    return _person_out(result["person"])


@router.post("/people/opening")
def opening(payload: OpeningIn, db: Session = Depends(get_db)):
    result = {}

    def change():
        person = svc.resolve_person(db, payload.person_id, payload.name)
        sign = 1 if payload.they_owe_me else -1
        svc.record_opening(person, sign * _paise(payload.amount_inr), payload.note.strip())
        result["person"] = person

    _commit(db, change)
    db.refresh(result["person"])
    return _person_out(result["person"])


@router.get("/people/match")
def match(name: str, db: Session = Depends(get_db)):
    person, confirmed = svc.match_person(db, name)
    return {"person_id": person.id if person else None,
            "name": person.name if person else None, "confirmed": confirmed}


class MergeIn(BaseModel):
    other_id: Optional[int] = None
    other_ids: List[int] = []


class LinkIn(BaseModel):
    txn_id: int
    person_id: int


@router.post("/people/link")
def link(payload: LinkIn, db: Session = Depends(get_db)):
    """Says that the name on this bank entry is this person."""
    person, txn = _person(db, payload.person_id), _txn(db, payload.txn_id)
    spelling = txn.merchant_clean or txn.merchant_raw
    if not spelling:
        raise HTTPException(422, "This entry has no name to link")
    _commit(db, lambda: svc.link_spelling(db, person, spelling))
    db.refresh(person)
    return _person_out(person)


@router.post("/people/{person_id}/name")
def rename(person_id: int, payload: NameIn, db: Session = Depends(get_db)):
    person = _person(db, person_id)
    _commit(db, lambda: svc.rename(db, person, payload.name))
    db.refresh(person)
    return _person_out(person)


@router.post("/people/{person_id}/merge")
def merge(person_id: int, payload: MergeIn, db: Session = Depends(get_db)):
    """Merges one or several names into this one, all or none."""
    person = _person(db, person_id)
    ids = list(dict.fromkeys(payload.other_ids + ([payload.other_id] if payload.other_id else [])))
    if not ids:
        raise HTTPException(422, "Choose at least one name to merge")
    result = {}

    def change():
        for other_id in ids:
            result["batch"] = svc.merge(db, person, _person(db, other_id), result.get("batch"))

    _commit(db, change)
    db.refresh(person)
    return {**_person_out(person), "batch": result["batch"]}


@router.get("/names/merges")
def merges(db: Session = Depends(get_db)):
    """Merges that can still be undone, newest first."""
    batches = {}
    for log in db.query(MergeLog).order_by(MergeLog.id.desc()).limit(200):
        keep = db.get(Person, log.keep_id)
        entry = batches.setdefault(log.batch, {
            "batch": log.batch, "into": keep.name if keep else "a merged name",
            "removed": [], "date": _day(log.created_at_utc)})
        entry["removed"].append(log.removed_name)
    return list(batches.values())[:20]


@router.post("/names/merges/{batch}/undo")
def undo_merge(batch: str, db: Session = Depends(get_db)):
    _commit(db, lambda: svc.undo_merge(db, batch))
    return {"status": "undone"}


@router.delete("/people/{person_id}/aliases")
def remove_alias(person_id: int, alias: str, db: Session = Depends(get_db)):
    person = _person(db, person_id)
    _commit(db, lambda: svc.remove_alias(db, person, alias))
    db.refresh(person)
    return _person_out(person)


@router.post("/people/{person_id}/aliases")
def add_alias(person_id: int, payload: NameIn, db: Session = Depends(get_db)):
    person = _person(db, person_id)
    _commit(db, lambda: svc.add_alias(db, person, payload.name))
    return _person_out(person)


@router.post("/people/{person_id}/payment")
def payment(person_id: int, payload: PaymentIn, db: Session = Depends(get_db)):
    person = _person(db, person_id)
    if payload.txn_id:
        txn = _txn(db, payload.txn_id)
        _commit(db, lambda: svc.record_payment(db, person, txn))
    else:
        _commit(db, lambda: svc.record_cash(db, person, _paise(payload.amount_inr or 0), payload.received))
    db.refresh(person)
    return _person_out(person)


@router.post("/people/{person_id}/settle-rest")
def settle_rest(person_id: int, db: Session = Depends(get_db)):
    person = _person(db, person_id)
    _commit(db, lambda: svc.settle_rest(db, person))
    db.refresh(person)
    return _person_out(person)


@router.delete("/people/entries/{entry_id}")
def undo_entry(entry_id: int, db: Session = Depends(get_db)):
    entry = db.get(BalanceEntry, entry_id)
    if not entry:
        raise HTTPException(404, "Nothing to undo")
    _commit(db, lambda: svc.undo(db, entry))
    return {"status": "undone"}


@router.get("/splits/pending")
def pending(db: Session = Depends(get_db)):
    """Payments still waiting to be told whether they were shared, newest first."""
    rows = db.query(Transaction).filter(
        Transaction.split_state == "pending", Transaction.status != "ignored",
        Transaction.transacted_at_utc >= datetime.utcnow() - timedelta(days=45),
    ).order_by(Transaction.transacted_at_utc.desc()).all()
    return [_bill_out(db, t) for t in rows]


@router.get("/splits/payments")
def payments(db: Session = Depends(get_db)):
    """Recent payments to pick from when the screenshot's own match is wrong or missing."""
    rows = db.query(Transaction).filter(
        Transaction.transaction_type == "debit", Transaction.status != "ignored",
        Transaction.card_type != "friend").order_by(Transaction.transacted_at_utc.desc()).limit(300).all()
    return [screenshot.payment_out(t) for t in rows]


@router.get("/splits/{txn_id}")
def get_split(txn_id: int, db: Session = Depends(get_db)):
    return _bill_out(db, _txn(db, txn_id))


class Line(BaseModel):
    text: str
    left: float
    top: float
    right: float
    bottom: float


class ScreenshotIn(BaseModel):
    lines: List[Line]
    txn_id: Optional[int] = None  # the payment being split, when it is already known


@router.post("/splits/read-screenshot")
def read_screenshot(payload: ScreenshotIn, db: Session = Depends(get_db)):
    """Takes the text the phone recognised, not the picture. Saves nothing."""
    draft = screenshot.read(db, [line.model_dump() for line in payload.lines],
                            _txn(db, payload.txn_id) if payload.txn_id else None)
    if not draft:
        raise HTTPException(422, "I couldn't find a split in this screenshot")
    return draft


@router.post("/splits/friend-paid")
def friend_paid(payload: FriendPaidIn, db: Session = Depends(get_db)):
    when = day_at(payload.day, payload.at and payload.at.replace(tzinfo=None))
    result = {}

    def change():
        person = svc.resolve_person(db, payload.person_id, payload.name)
        result["txn"] = svc.friend_paid(db, person, _paise(payload.my_share_inr),
                                        payload.title.strip() or "Paid by a friend", payload.category, when)

    _commit(db, change)
    return _bill_out(db, result["txn"])


def _known_category(db: Session, name: Optional[str]) -> Optional[str]:
    """The phone's list may be older than the server's, so a name is checked before anything is saved."""
    if not name:
        return None
    category = categories.known(db, name)
    if not category:
        raise HTTPException(422, f"There is no category called {name.strip()}")
    return category


def _file_under(txn: Transaction, category: Optional[str]) -> None:
    if category:
        txn.category = category
        txn.needs_review = False
        txn.review_source = "user"
        txn.reviewed_at_utc = datetime.utcnow()


@router.post("/splits/{txn_id}")
def split(txn_id: int, payload: SplitIn, db: Session = Depends(get_db)):
    txn = _txn(db, txn_id)
    category = _known_category(db, payload.category)

    def change():
        svc.split_bill(db, txn, _paise(payload.my_share_inr),
                       [(s.person_id, s.name, _paise(s.amount_inr)) for s in payload.people],
                       paid=None if all(s.paid is None for s in payload.people)
                       else [i for i, s in enumerate(payload.people) if s.paid],
                       carried=payload.carried)
        _file_under(txn, category)

    _commit(db, change)
    return _bill_out(db, txn)


@router.post("/splits/{txn_id}/just-me")
def just_me(txn_id: int, payload: Optional[JustMeIn] = None, db: Session = Depends(get_db)):
    txn = _txn(db, txn_id)
    category = _known_category(db, payload.category if payload else None)

    def change():
        svc.not_shared(db, txn)
        _file_under(txn, category)

    _commit(db, change)
    return _bill_out(db, txn)
