"""
The types and categories an entry can have. The website and the phone app both
read this, so the two cannot drift apart. Only the category is stored: the type
follows from it, and from whether money was paid or received.
"""
from app.categorizer.money_movement import (
    CARD_BILL, CASH, INVESTMENT, PASS_THROUGH, POT_CONTRIBUTION, SELF_TRANSFER, SET_ASIDE)

REPAYMENT = "Repayments"
DIVIDENDS = "Dividends & Interest"
MEAL_WALLET = "Meal Wallet"
INCOME_CATEGORIES = ["Salary", DIVIDENDS, "Rewards & Cashback", MEAL_WALLET, "Other Income"]

# (stored value, label). An empty value means "pick a category".
PAID_TYPES = [("", "Spending"), (REPAYMENT, "Repayment"), (SELF_TRANSFER, "Own transfer"),
              (SET_ASIDE, "Set aside"), (PASS_THROUGH, "Pass-through"), (CARD_BILL, "Card bill payment"), (INVESTMENT, "Investment"),
              (CASH, "Cash withdrawal")]
RECEIVED_TYPES = [("", "Income"), (REPAYMENT, "Repayment"), (PASS_THROUGH, "Pass-through"),
                  (POT_CONTRIBUTION, "Shared contribution"), (SELF_TRANSFER, "Own transfer"), (CARD_BILL, "Card bill payment")]

# Categories that are a type of their own: neither spending nor income
MOVEMENT_TYPE_VALUES = [REPAYMENT, PASS_THROUGH, POT_CONTRIBUTION, SELF_TRANSFER, CARD_BILL, INVESTMENT, CASH]

_NOT_SPENDING = {REPAYMENT, PASS_THROUGH, SELF_TRANSFER, CARD_BILL, INVESTMENT, CASH, POT_CONTRIBUTION, SET_ASIDE,
                 "Transfers", "Uncategorized", *INCOME_CATEGORIES}


def type_options(all_names: list) -> dict:
    as_list = lambda pairs: [{"value": v, "label": l} for v, l in pairs]
    return {
        "paid": as_list(PAID_TYPES),
        "received": as_list(RECEIVED_TYPES),
        "spending": [n for n in all_names if n not in _NOT_SPENDING],
        "income": INCOME_CATEGORIES,
    }
