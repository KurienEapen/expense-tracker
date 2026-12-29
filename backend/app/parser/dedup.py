"""
Decides whether two captured messages describe the same event.

Guiding trade-off: a transaction recorded twice is visible and can be dismissed,
a real purchase merged away is silently lost. When unsure, keep both.
"""
import re
from datetime import timedelta
from typing import List, Optional

from sqlalchemy.orm import Session

from app.models.raw_message import RawMessage
from app.models.transaction import Transaction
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

def find_matching_transaction(db: Session, raw: RawMessage, parsed) -> Optional[Transaction]:
    """
    Returns the existing transaction that `raw` is a second report of, or None.

    1. Both sides quote reference numbers: they decide, either way.
    2. Both state the same remaining balance, minutes apart: the money left once.
    3. Otherwise all of these must hold: captured within a few minutes, from a sender the
       transaction has not already been reported by, no conflicting card digits, and either
       compatible merchant names, or (one name missing) an SMS paired with a notification.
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
