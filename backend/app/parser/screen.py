"""
Messages that mention an amount but record no money moving: OTPs, reminders,
payment requests, advance notices, offers and the like. Checked before any parsing.
"""
import re
from typing import Optional

_PATTERNS = [
    ("otp", r"\bOTP\s*(?::|for\b|is\b)|\bis\s+the\s+OTP\b|\bOTP\s+for\s+your\b"),
    ("due reminder", r"\bis\s+due\b|\bminimum\s+(?:amount\s+)?due\b|\btotal\s+amount\s+due\b"),
    ("statement", r"\bstatement\b.{0,80}\bis\s+generated\b"),
    ("advance notice", r"\bwill\s+be\s+(?:auto[- ]?)?debited\b"),
    ("payment request", r"\brequest\s+to\s+set\s+up\s+autopay\b|\bhas\s+requested\s+(?:money|a\s+payment|payment|Rs|₹)|\bpayment\s+request\b"),
    ("alert notice", r"SMS\s+alerts?\b.{0,90}\b(?:stop|discontinu)|\b(?:stop|discontinu)\w*\b.{0,40}\bSMS\s+alerts?\b"),
    ("broker balance report", r"\breported\s+your\s+Fund\s+bal"),
    ("beneficiary confirmation", r"\bcredited\s+to\s+the\s+beneficiary\b|\byour\s+NEFT\s+transaction\b.{0,120}\bhas\s+been\s+credited\s+to\b"),
    ("offer", r"\bcredited\s+with\s+up\s+to\b|\bup\s+to\s+(?:Rs\.?|INR|₹)\s*[\d,]+\s+(?:off|cashback)\b|\buse\s+code\b|\b(?:get|win|earn|avail)\s+(?:flat\s+|up\s+to\s+)?(?:Rs\.?|INR|₹)\s*[\d,]+"),
    ("failed payment", r"\b(?:was|has\s+been|is)\s+declined\b|\b(?:transaction|payment)\b.{0,60}\b(?:failed|declined|unsuccessful)\b"),
]
# A payment alert may carry these in its footer ("Never share your OTP"), so they only
# count against a message that does not say money already moved
_FOOTER_PRONE = {"otp", "due reminder", "statement", "alert notice"}
_COMPLETED = re.compile(r"(?<!will be )(?<!to be )\b(?:debited|spent|credited)\b", re.IGNORECASE)

_COMPILED = [(name, re.compile(p, re.IGNORECASE | re.DOTALL)) for name, p in _PATTERNS]

# The catch-all parser only records a message that says money moved
MOVEMENT_WORDS = re.compile(
    r"\b(?:debited|spent|paid|withdrawn|sent|credited|received|refund(?:ed)?|cashback|charged|"
    r"transferred|used\s+at|payment\s+successful|payment\s+of)\b",
    re.IGNORECASE,
)

def non_transaction_reason(body: str) -> Optional[str]:
    """Why this message is not a transaction, or None if it may be one."""
    completed = bool(_COMPLETED.search(body or ""))
    for name, pattern in _COMPILED:
        if completed and name in _FOOTER_PRONE:
            continue
        if pattern.search(body or ""):
            return name
    return None
