"""One definition of "spending" and of a period, shared by every total on the dashboard."""
from datetime import date, datetime, time, timedelta
from typing import Optional, Tuple

from sqlalchemy import case, func

from app.categorizer.money_movement import NON_SPEND_CATEGORIES
from app.models.transaction import Transaction

IST = timedelta(hours=5, minutes=30)

def ist_date(t: Transaction) -> date:
    return (t.transacted_at_utc + IST).date()

NO_TIME = time(12)  # what a day with no clock time is stored as


def day_at(day: Optional[date] = None, clock: Optional[time] = None) -> datetime:
    """UTC moment for a day in India, today if not given. Without a clock time it is stored as NO_TIME."""
    day = day or (datetime.utcnow() + IST).date()
    if clock == NO_TIME:
        clock = time(12, 0, 1)  # said to be noon, which is not the same as not said
    return datetime.combine(day, clock or NO_TIME) - IST


def has_time(moment: datetime) -> bool:
    return (moment + IST).time() != NO_TIME


def period_bounds(start: Optional[date], end: Optional[date]) -> Tuple[Optional[datetime], Optional[datetime]]:
    """UTC [from, until) covering the IST calendar days start..end inclusive."""
    since = datetime.combine(start, datetime.min.time()) - IST if start else None
    until = datetime.combine(end + timedelta(days=1), datetime.min.time()) - IST if end else None
    return since, until

def apply_period(query, start: Optional[date], end: Optional[date]):
    since, until = period_bounds(start, end)
    if since:
        query = query.filter(Transaction.transacted_at_utc >= since)
    if until:
        query = query.filter(Transaction.transacted_at_utc < until)
    return query

def is_spend(t: Transaction) -> bool:
    return t.transaction_type == "debit" and not t.fund_id and t.category not in NON_SPEND_CATEGORIES + ["Repayments", "Repayment"]

def is_income(t: Transaction) -> bool:
    return t.transaction_type == "credit" and t.category not in NON_SPEND_CATEGORIES + ["Repayments", "Repayment"]

NO_MERCHANT = "No merchant name"

def merchant_label(t: Transaction) -> str:
    """The name Trends groups by. The bank's own reference (e.g. BIL*NEFT*...) says more than a blank name."""
    return next((n for n in ((t.own_name or "").strip(), (t.merchant_clean or "").strip(), (t.merchant_raw or "").strip())
                 if n.lower() not in ("", "transaction")), NO_MERCHANT)

def merchant_is(name: str):
    """The same rule as merchant_label, as a query filter."""
    own, clean, raw = (func.trim(func.coalesce(c, "")) for c in (
        Transaction.own_name, Transaction.merchant_clean, Transaction.merchant_raw))
    label = case((own != "", own),
                 (func.lower(clean).notin_(["", "transaction"]), clean),
                 (func.lower(raw).notin_(["", "transaction"]), raw), else_=NO_MERCHANT)
    return func.lower(label) == func.lower(name.strip())

def spend_paise(t: Transaction) -> int:
    """The user's own share of a split bill, otherwise the whole amount."""
    return t.my_share_paise if (t.is_split and t.my_share_paise is not None) else t.amount_paise
