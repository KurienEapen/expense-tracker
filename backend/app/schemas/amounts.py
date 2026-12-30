"""
Amounts typed by the user, in rupees. The refusal is one plain sentence, because the website
and the phone app show `detail` as it is, and it comes before a route has changed anything.
"""
import math

from fastapi import HTTPException
from pydantic import ValidationError, WrapValidator
from typing_extensions import Annotated

# ₹10 crore: far above any payment here, and well inside what the database can add up
MAX_PAISE = 10_000_000_000


def rupees(what: str = "The amount", zero_ok: bool = False):
    """The type of an amount field: a real number of rupees, worth at least one paisa."""
    def check(value, parse):
        try:
            inr = parse(value)
        except ValidationError:
            inr = math.nan
        # Python's JSON reader lets NaN and Infinity through
        if not math.isfinite(inr) and inr != math.inf:
            raise HTTPException(422, f"{what} must be a number")
        if inr < 0 and zero_ok:
            raise HTTPException(422, f"{what} can't be less than zero")
        if inr < 0 or (inr == 0 and not zero_ok):
            raise HTTPException(422, f"{what} must be more than zero")
        if inr > MAX_PAISE / 100:
            raise HTTPException(422, f"{what} is too large")
        if inr and round(inr * 100) == 0:
            raise HTTPException(422, f"{what} must be at least one paisa (0.01)")
        return inr
    return Annotated[float, WrapValidator(check)]
