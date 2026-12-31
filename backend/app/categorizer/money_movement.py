"""
Money that moves without being spent: card bill payments, investments, cash taken out
and transfers between the user's own accounts. These are kept in the ledger but left
out of spending totals.
"""
import json
import os
import re
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.models.transaction import Transaction

SELF_TRANSFER = "Self Transfer"
CARD_BILL = "Card Bill Payment"
INVESTMENT = "Investment"
CASH = "Cash Withdrawal"
# Other people's money paid into a shared account: neither income nor spending
POT_CONTRIBUTION = "Shared Contribution"
# Money paid out that comes back, not necessarily from the same person
PASS_THROUGH = "Pass-through"
# Moved to an account kept for one purpose: spending, though the money has not left yet
SET_ASIDE = "Set aside"
NON_SPEND_CATEGORIES = [SELF_TRANSFER, CARD_BILL, INVESTMENT, CASH, POT_CONTRIBUTION, PASS_THROUGH]

_CASH = re.compile(r"CASH\s*WDL|ATM\s*WDL|\bcash\s+withdraw", re.I)
_CARD_BILL_DEBIT = re.compile(r"\bCRED\s+credited\b|\bcredit\s+card\s+(?:bill\s+)?payment\b", re.I)
_CARD_BILL_CREDIT = re.compile(
    r"\bpayment\s+of\b.{0,40}\b(?:received|posted)\b|\bpayment\b.{0,60}\bcredited\s+to\s+your\s+card\b"
    r"|\breceived\s+a\s+payment\s+of\b.{0,80}\bcredit\s+card\b"
    r"|\bpayment\s+of\b.{0,120}\bcredit\s+card\s+was\s+successful\b",
    re.I | re.S,
)
_INVESTMENT = re.compile(r"ZERODHA|UPSTOX|\bGROWW\b|INDIAN\s+CLEARING|MUTUAL\s+FUND|\bSIP\b|\bNPS\b", re.I)
_WALLET_TOPUP = re.compile(r"\bwallet\b.{0,80}\bsuccessfully\s+recharged\b", re.I | re.S)
# Who a debit went to
_PAYEE = re.compile(r";\s*(.{2,40}?)\s+credited\b|&\s*Acct\s+(\S+)\s+credited", re.I)

_OWN_FILE = Path(__file__).resolve().parents[2] / "own_accounts.json"

@lru_cache(maxsize=1)
def own_accounts() -> dict:
    """
    The user's own name spellings and account digits, read from a local file that is
    not in git: {"names": [...], "accounts": [...]}. Missing file means none.
    """
    path = Path(os.environ.get("OWN_ACCOUNTS_FILE", _OWN_FILE))
    if not path.is_file():
        return {"names": [], "accounts": []}
    data = json.loads(path.read_text())
    return {
        "names": [n.lower() for n in data.get("names", [])],
        "accounts": [str(a) for a in data.get("accounts", [])],
    }

def classify_movement(body: str, merchant: Optional[str], transaction_type: str) -> Optional[str]:
    """The non-spending category for this message, or None if it is spending or income."""
    body = body or ""
    own = own_accounts()
    if _WALLET_TOPUP.search(body):
        return SELF_TRANSFER
    if transaction_type == "debit":
        if _CASH.search(body):
            return CASH
        if (merchant or "").strip().lower() == "cred" or _CARD_BILL_DEBIT.search(body):
            return CARD_BILL
        if _INVESTMENT.search(body):
            return INVESTMENT
        payee = _PAYEE.search(body)
        if payee:
            name, account = payee.group(1), payee.group(2)
            if name and any(n == name.strip().lower() for n in own["names"]):
                return SELF_TRANSFER
            if account and any(account.endswith(a) for a in own["accounts"]):
                return SELF_TRANSFER
    elif transaction_type == "credit":
        if _CARD_BILL_CREDIT.search(body):
            return CARD_BILL
        if any(n in body.lower() for n in own["names"]):
            return SELF_TRANSFER
    return None

_ACH_CREDIT = re.compile(r"\bInfo\s+ACH\*", re.I)

def is_bank_credit(body: str, transaction_type: str) -> bool:
    """Dividends and interest arriving by ACH: income that needs no question."""
    return transaction_type == "credit" and bool(_ACH_CREDIT.search(body or ""))

def link_self_transfers(db: Session, txn: Transaction) -> None:
    """
    Marks both halves of a transfer between own accounts. A debit and a credit of one
    amount belong together if they quote the same reference number, or if one side is
    already known to be a self transfer and they arrived close together.
    """
    from app.parser.dedup import extract_references

    raw = txn.raw_message
    if not raw or txn.status == "ignored":
        return
    others = db.query(Transaction).filter(
        Transaction.amount_paise == txn.amount_paise,
        Transaction.transaction_type != txn.transaction_type,
        Transaction.status != "ignored",
    ).all()
    for other in others:
        if not other.raw_message:
            continue
        gap = abs(other.raw_message.received_at_utc - raw.received_at_utc)
        same_reference = bool(extract_references(raw.body) & extract_references(other.raw_message.body))
        debit = txn if txn.transaction_type == "debit" else other
        # Without a shared reference, never claim a payment that names who it went to
        one_side_known = (SELF_TRANSFER in (txn.category, other.category)
                          and txn.amount_paise >= 100000 and not debit.merchant_clean)
        if (same_reference and gap <= timedelta(days=2)) or (one_side_known and gap <= timedelta(hours=6)):
            for side in (txn, other):
                if side.review_source in (None, "auto"):
                    side.category = SELF_TRANSFER
                    side.needs_review = False
            db.commit()
            return
