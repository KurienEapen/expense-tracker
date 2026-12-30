"""Statement import: see what a file would add, add it, take it back."""
import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services import statement as svc

router = APIRouter()


def _run(db: Session, work):
    try:
        return work()
    except svc.StatementError as error:
        db.rollback()
        raise HTTPException(422, str(error))


@router.get("/accounts")
def list_accounts(db: Session = Depends(get_db)):
    return [{"value": a.value, "label": a.label} for a in svc.accounts(db)]


@router.post("/preview")
def preview(account: str = Form(""), file: UploadFile = File(...), db: Session = Depends(get_db)):
    """What this file would add. Saves nothing."""
    return _run(db, lambda: svc.preview(db, account, file.file.read(svc.MAX_BYTES + 1)))


@router.post("/import")
def add(account: str = Form(""), rows: str = Form("[]"), file: UploadFile = File(...),
        db: Session = Depends(get_db)):
    """Adds the ticked rows. `rows` is a JSON list of keys from the preview: amounts come from the file."""
    try:
        ticked = json.loads(rows)
    except ValueError:
        ticked = None
    if not isinstance(ticked, list) or not all(isinstance(k, str) for k in ticked):
        raise HTTPException(422, "The list of ticked entries could not be read")
    return _run(db, lambda: svc.add(db, account, file.file.read(svc.MAX_BYTES + 1), ticked))


@router.post("/imports/{import_id}/undo")
def undo(import_id: int, db: Session = Depends(get_db)):
    return _run(db, lambda: svc.undo(db, import_id))
