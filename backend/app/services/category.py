"""
Categories the user adds. The built-in ones are fixed: they can't be renamed or deleted,
and no new category may take one of their names or a short form of it.
"""
import re
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.categorizer.catalog import CATEGORY_ALIASES, all_categories
from app.categorizer.types import PAID_TYPES, RECEIVED_TYPES, type_options
from app.models.amount_rule import AmountRule
from app.models.category_budget import CategoryBudget
from app.models.custom_category import CustomCategory
from app.models.merchant_rule import MerchantRule
from app.models.people import BalanceEntry, Person
from app.models.pot import PotAccount, PotChange
from app.models.transaction import Transaction

# Everywhere a category's name is kept, so none is left behind under a name that is gone
_KEPT_IN = [Transaction.category, MerchantRule.category, AmountRule.category, Person.default_category,
            PotAccount.category, PotChange.prev_category, BalanceEntry.prev_category]


class CategoryError(ValueError):
    pass


def _key(name: str) -> str:
    """'health and  medical' and 'Health & Medical' are the same name."""
    return re.sub(r"\s+", " ", re.sub(r"\s*(&|\band\b)\s*", " & ", name.lower())).strip()


def _fixed() -> dict:
    """{name, short form or type label: the category it already stands for}"""
    fixed = {_key(short): full for short, full in CATEGORY_ALIASES.items()}
    fixed.update({_key(label): label for _, label in PAID_TYPES + RECEIVED_TYPES})
    fixed.update({_key(name): name for name in [*all_categories(), "Other", "Uncategorized"]})
    return fixed


def added(db: Session) -> list:
    """The user's own. One that has since become built in is not theirs to delete."""
    fixed = _fixed()
    return [c for c in db.query(CustomCategory).order_by(func.lower(CustomCategory.name)) if _key(c.name) not in fixed]


def known(db: Session, name: str) -> Optional[str]:
    """The category as it is listed, or None if there is no such category."""
    wanted = _key(name or "")
    return _fixed().get(wanted) or next((c.name for c in added(db) if _key(c.name) == wanted), None)


def add(db: Session, name: str) -> CustomCategory:
    name = " ".join((name or "").split())
    if not 2 <= len(name) <= 40 or not re.search(r"\w", name):
        raise CategoryError("Use between 2 and 40 characters")
    taken = known(db, name)
    if taken:
        raise CategoryError(f"{taken} is already in the list" if _key(taken) == _key(name)
                            else f"“{name}” already means {taken}")
    category = CustomCategory(name=name)
    db.add(category)
    db.commit()
    return category


def uses(db: Session, name: str) -> dict:
    count = lambda column: db.query(func.count()).filter(column == name).scalar()
    return {"entries": count(Transaction.category),
            "used": any(count(column) for column in [*_KEPT_IN, CategoryBudget.category])}


def delete(db: Session, category: CustomCategory, move_to: Optional[str]) -> int:
    """Returns how many entries moved. Nothing changes unless everything does."""
    name, use = category.name, uses(db, category.name)
    if category not in added(db):
        raise CategoryError(f"{name} is built in and can't be deleted")
    if use["used"]:
        choices = type_options([*all_categories(), *[c.name for c in added(db)], "Other"])["spending"]
        if not move_to:
            raise CategoryError(f"{name} is in use. Choose a category to move it to")
        if move_to == name or move_to not in choices:
            raise CategoryError("Choose another category from the list")
        for column in _KEPT_IN:
            db.query(column.class_).filter(column == name).update({column: move_to}, synchronize_session=False)
        # The other category may have a budget of its own
        db.query(CategoryBudget).filter(CategoryBudget.category == name).delete(synchronize_session=False)
    db.delete(category)
    db.commit()
    return use["entries"]
