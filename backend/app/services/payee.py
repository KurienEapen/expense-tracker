"""
Guesses whether a bank name is a person or a business, from the ledger alone:
no name leaves the server. A choice made by the user always wins over this.
"""
import re
from typing import Optional

from sqlalchemy.orm import Session

from app.categorizer.catalog import match_catalog_category
from app.models.transaction import Transaction

# The bank's own lines: not anybody
_NOBODY = re.compile(r"^(transaction$|own |card payment|cashback|gst |sms charges|fuel surcharge|pluxee meal wallet)|^\d+$", re.I)
_TITLE = re.compile(r"^(mr|mrs|ms|miss|dr)\.?\s", re.I)
# Banks cut names short, so several words are matched by their beginnings
_BUSINESS = re.compile(
    r"\b(traders?|stores?|mart|hotel|resto\w*|cafe|bak\w*|foods?|sweets|supermarket|market\w*|mall|ltd|limited|"
    r"pvt|private|agen\w*|enterprises|medicals?|pharma\w*|textiles?|silks|fuels?|petroleum|studio|salon|cinemas?|"
    r"toll|plaza|tech\w*|india|cloud|pay|charge\w*|services|solutions|hospital|clinic|allerg\w*|identifi\w*|"
    r"international|metro|bmtc|ksrtc|rail\w*|airlines?|airways|amazon\w*|google|zomato|swiggy|blinkit|zepto|uber|cred|zerodha|lic|sip|bank|club|cuisine)\b"
    r"|div\s?\d|\bint-?div\b|\bidiv\b|^the\s", re.I)
# Money to these goes to an organisation, whatever its name looks like
_ORGANISATION_CATEGORIES = {"Investment", "Bills & Utilities", "Rewards & Cashback", "Dividends & Interest"}
# Only merchants take cards and wallets (when paying: money received proves nothing)
_MERCHANT_ACCOUNTS = {"credit", "prepaid", "debit", "friend"}
# Words of letters, or a UPI id such as "asha nair102"
_PERSONAL = re.compile(r"^[a-z][a-z.']*(\s+[a-z0-9.']+){0,3}\d*(\s+\w)?$", re.I)


def guess_kind(name: Optional[str], paid_on: set, categories: set) -> Optional[str]:
    """'person', 'business', or None where there is nobody to speak of."""
    name = " ".join((name or "").split())
    if not name or _NOBODY.search(name):
        return None
    if _TITLE.match(name):
        return "person"
    if _BUSINESS.search(name) or categories & _ORGANISATION_CATEGORIES:
        return "business"
    if match_catalog_category(name) not in (None, "Repayments", "Transfers"):
        return "business"
    if paid_on & _MERCHANT_ACCOUNTS:
        return "business"
    return "person" if _PERSONAL.match(name) else None


def guesses(db: Session, names: Optional[list] = None) -> dict:
    """{bank name: kind or None} for the given names, or every name in the ledger."""
    query = db.query(Transaction.merchant_clean, Transaction.card_type, Transaction.category,
                     Transaction.transaction_type).filter(Transaction.merchant_clean.isnot(None))
    if names is not None:
        query = query.filter(Transaction.merchant_clean.in_(names))
    seen = {}
    for name, card_type, category, direction in query.distinct():
        cards, categories = seen.setdefault(name, (set(), set()))
        if direction == "debit":
            cards.add(card_type)
        categories.add(category)
    return {name: guess_kind(name, *facts) for name, facts in seen.items()}
