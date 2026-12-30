"""
Decides whether two captured messages describe the same event.

Guiding trade-off: a transaction recorded twice is visible and can be dismissed,
a real purchase merged away is silently lost. When unsure, keep both.
"""
import re
from datetime import timedelta
from typing import List, Optional

from sqlalchemy.orm import Session

from app.models.raw_message import STATEMENT_ROW, RawMessage
from app.models.transaction import Transaction
from app.parser.engine import IST
from app.parser.normalizer import normalize_sender

# An identical text with nothing unique in it is only a re-capture this close together
RECAPTURE_WINDOW = timedelta(seconds=120)
# An identical text (or reference number) that does carry something unique
SAME_EVENT_HORIZON = timedelta(days=7)
# Two different messages about one payment (bank SMS + app notification)
CROSS_CAPTURE_WINDOW = timedelta(minutes=5)

REFERENCE_REGEX = re.compile(
    r"\b(?:UPI\s*Ref(?:\s*No)?|UPI|Ref(?:erence)?(?:\s*(?:No|number))?|UTR|RRN|NEFT|IMPS)"
    r"[\s.:#\-]*([A-Z]{0,6}\d{9,})",
    re.IGNORECASE,
)
# A clock time with seconds, or a running balance / limit, differs between purchases
UNIQUE_DETAIL_REGEX = re.compile(
    r"\b\d{1,2}:\d{2}:\d{1,2}\b"
    r"|avl\.?\s*(?:bal|limit)|available\s+(?:bal|limit)|updated\s+balance|a/c\s+bal",
    re.IGNORECASE,
)

BALANCE_REGEX = re.compile(
    r"(?:avl\.?\s*bal|available\s+bal(?:ance)?|updated\s+balance)"
    r"(?:\s+is)?[\s.:]*(?:Rs\.?|INR|₹)?\s*([0-9][0-9,]*(?:\.[0-9]+)?)",
    re.IGNORECASE,
)

def extract_balances(body: str) -> set:
    return {float(b.replace(",", "")) for b in BALANCE_REGEX.findall(body or "")}

def extract_references(body: str) -> set:
    return {m.upper() for m in REFERENCE_REGEX.findall(body or "")}

def find_recapture(db: Session, sender: str, body: str, received_at_ms: int) -> Optional[RawMessage]:
    """
    Returns the stored message that this one is a second copy of: same sender and same text
    (re-sent outbox item, backfill after live capture, re-posted notification).
    """
    body = body.strip()
    sender_key = normalize_sender(sender)
    identifies_event = bool(extract_references(body) or UNIQUE_DETAIL_REGEX.search(body))
    window = SAME_EVENT_HORIZON if identifies_event else RECAPTURE_WINDOW
    window_ms = int(window.total_seconds() * 1000)

    nearby = db.query(RawMessage).filter(
        RawMessage.received_at_ms.between(received_at_ms - window_ms, received_at_ms + window_ms)
    ).all()
    for raw in nearby:
        if raw.body.strip() == body and normalize_sender(raw.sender) == sender_key:
            return raw
    return None

def _merchant_words(name: Optional[str]) -> List[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if not w.isdigit()]

def _merchants_compatible(a: List[str], b: List[str]) -> bool:
    """True if a word of one name appears in the other ('ASHA R' ~ 'asharao@okbank')."""
    joined_a, joined_b = "".join(a), "".join(b)
    return (any(len(w) >= 4 and w in joined_b for w in a)
            or any(len(w) >= 4 and w in joined_a for w in b)
            or joined_a == joined_b)

# Words that say nothing about who was paid: two shops are not one because both are a "store"
_COMMON_WORDS = set("private limited pvt ltd llp india indian the and shop store stores mart market traders "
                    "enterprises services service company payment payments online bank upi pos imps neft rtgs "
                    "mmt inft bil onl info ref txn from transfer".split())

def _telling_words(name: Optional[str]) -> List[str]:
    return [w for w in _merchant_words(name) if len(w) > 2 and w not in _COMMON_WORDS]

def names_agree(a: Optional[str], b: Optional[str]) -> Optional[bool]:
    """Whether two names can be one payee, or None if either says too little to tell."""
    if _merchant_words(a) and _merchant_words(a) == _merchant_words(b):
        return True
    a, b = _telling_words(a), _telling_words(b)
    if not a or not b:
        return None
    return bool(set(a) & set(b)) or _merchants_compatible(a, b)

def same_name(a: Optional[str], b: Optional[str]) -> bool:
    """Stricter: one name holds every word of the other. Two shops can share "Hotel", or a city."""
    if _merchant_words(a) and _merchant_words(a) == _merchant_words(b):
        return True
    a, b = _telling_words(a), _telling_words(b)

    def holds(words, other):
        return all(w in other or (len(w) >= 4 and w in "".join(other)) for w in words)

    return bool(a and b) and (holds(a, b) or holds(b, a))

def digits_agree(a: Optional[str], b: Optional[str]) -> bool:
    # ICICI's messages give three digits, others four
    return bool(a and b) and (a.endswith(b) or b.endswith(a))

def _days_before_statement(txn: Transaction, captures: List[RawMessage], parsed) -> Optional[int]:
    """
    For a payment known only from an imported statement: how many days before that row this
    message's payment was made, or None if it is another payment. A statement dates a payment
    on the day it was made or later, never earlier, so tomorrow's equal payment stays apart.
    """
    if len(captures) != 1 or captures[0].app_package != STATEMENT_ROW:
        return None
    if parsed.transacted_at_utc > captures[0].ingested_at_utc:
        return None  # paid after the statement was imported, so it can't have been on it
    name = parsed.merchant_clean or parsed.merchant_raw
    days = ((txn.transacted_at_utc + IST).date() - (parsed.transacted_at_utc + IST).date()).days
    if parsed.card_type == "upi" and not parsed.card_last4:
        # A UPI app doesn't say which account paid: only the same payee on the same day will do
        same = days == 0 and "upi" in captures[0].body.lower() and names_agree(name, txn.merchant_clean)
        return 0 if same else None
    if txn.issuer.lower() != parsed.issuer.lower() or not digits_agree(txn.card_last4, parsed.card_last4):
        return None
    if name and txn.merchant_clean and names_agree(name, captures[0].body) is False:
        return None
    return days if 0 <= days <= (5 if txn.card_type == "credit" else 1) else None

def find_matching_transaction(db: Session, raw: RawMessage, parsed) -> Optional[Transaction]:
    """
    Returns the existing transaction that `raw` is a second report of, or None.

    1. Both sides quote reference numbers: they decide, either way.
    2. Both state the same remaining balance, minutes apart: the money left once.
    3. Otherwise all of these must hold: captured within a few minutes, from a sender the
       transaction has not already been reported by, no conflicting card digits, and either
       compatible merchant names, or (one name missing) an SMS paired with a notification.
    A row imported from a statement has no time of day, so it is compared by day instead.
    """
    refs = extract_references(raw.body)
    sender_key = normalize_sender(raw.sender)
    words = _merchant_words(parsed.merchant_clean or parsed.merchant_raw)

    candidates = db.query(Transaction).filter(
        Transaction.amount_paise == parsed.amount_paise,
        Transaction.transaction_type == parsed.transaction_type,
    ).all()

    matches = []
    for txn in candidates:
        captures = db.query(RawMessage).filter(
            (RawMessage.id == txn.raw_message_id) | (RawMessage.merged_into_txn_id == txn.id)
        ).all()
        captures = [c for c in captures if c.id != raw.id]
        if not captures:
            continue

        gap = min(abs(c.received_at_utc - raw.received_at_utc) for c in captures)

        known_refs = set().union(*(extract_references(c.body) for c in captures))
        if refs and known_refs:
            if refs & known_refs and gap <= SAME_EVENT_HORIZON:
                matches.append((0, gap, txn.id, txn))
            continue

        days = _days_before_statement(txn, captures, parsed)
        if days is not None:
            matches.append((1, timedelta(days=days), txn.id, txn))
            continue
        if gap > CROSS_CAPTURE_WINDOW:
            continue
        if extract_balances(raw.body) & set().union(*(extract_balances(c.body) for c in captures)):
            matches.append((0, gap, txn.id, txn))
            continue
        # One sender reports one payment once: a second message from it is a second payment
        if any(normalize_sender(c.sender) == sender_key for c in captures):
            continue
        if parsed.card_last4 and txn.card_last4 and parsed.card_last4 != txn.card_last4:
            continue

        known_words = _merchant_words(txn.merchant_clean or txn.merchant_raw)
        if words and known_words:
            if not _merchants_compatible(words, known_words):
                continue
        else:
            sources = {c.source for c in captures} | {raw.source}
            if not {"sms", "notification"} <= sources:
                continue
        matches.append((1, gap, txn.id, txn))

    return min(matches, key=lambda m: m[:3])[3] if matches else None
