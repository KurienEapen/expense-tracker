"""An impossible amount is refused with one plain sentence and changes nothing. All values are made up."""
from datetime import datetime

import pytest

from app.core.database import Base
from app.models.raw_message import RawMessage
from app.models.transaction import Transaction

# Written as JSON by hand: Python's reader accepts NaN and Infinity, and 1e999 becomes infinite
NEVER = ["-5", "NaN", "Infinity", "-Infinity", "1e999", "0.001", "1000000001", "9" * 400, '"NaN"', '"abc"', "null", "[]"]
SHARE = '{"my_share_inr": 20, "people": [{"name": "Priya Sample", "amount_inr": %s}]}'

ROUTES = {
    "convert": ("/api/v1/ingest/convert-raw/1", '{"amount_inr": %s, "merchant": "Shop", "category": "Grocery"}'),
    "split": ("/api/v1/transactions/1/split", '{"my_share_inr": %s}'),
    "my share": ("/api/v1/splits/1", '{"my_share_inr": %s, "people": [{"name": "Priya Sample", "amount_inr": 20}]}'),
    "their share": ("/api/v1/splits/1", SHARE),
    "friend paid": ("/api/v1/splits/friend-paid", '{"name": "Priya Sample", "my_share_inr": %s, "title": "Dinner"}'),
    "cash": ("/api/v1/people/1/payment", '{"amount_inr": %s, "received": true}'),
    "opening": ("/api/v1/people/opening", '{"name": "Asha Sample", "amount_inr": %s, "they_owe_me": true}'),
    "pass-through": ("/api/v1/pass-through/earlier", '{"day": "2026-10-20", "amount_inr": %s, "note": "Tickets"}'),
    "budget": ("/api/v1/budgets", '{"category": "Grocery", "budget_limit_inr": %s}'),
    "budget, other name": ("/api/v1/budgets", '{"category": "Grocery", "monthly_budget_inr": %s}'),
}
# Zero is a real answer here: "I paid for everyone else"
ZERO_OK = ("split", "my share")
# Leaving these out has a meaning of its own, tested where that meaning is
OPTIONAL = ("cash", "budget", "budget, other name")


@pytest.fixture
def ledger(client, db):
    db.add(RawMessage(id=1, idempotency_key="k", source="sms", sender="VM-SAMPLE-S", body="Sample message", device_id="t",
                      received_at_ms=1, received_at_utc=datetime(2026, 12, 1)))
    db.add(Transaction(id=1, source="sms", issuer="X", card_type="account", transaction_type="debit",
                       amount_paise=10000, category="Grocery", transacted_at_utc=datetime(2026, 12, 1), status="settled"))
    db.commit()
    res = client.post("/api/v1/people/opening", json={"name": "Priya Sample", "amount_inr": 5, "they_owe_me": True})
    assert res.status_code == 200, res.text
    return client


def everything(db):
    db.expire_all()
    return {t.name: [tuple(r) for r in db.execute(t.select())] for t in Base.metadata.sorted_tables}


def post(client, route, amount):
    url, body = ROUTES[route]
    return client.post(url, content=body % amount, headers={"Content-Type": "application/json"})


@pytest.mark.parametrize("amount", NEVER + ["0"])
@pytest.mark.parametrize("route", ROUTES)
def test_impossible_amounts_change_nothing(ledger, db, route, amount):
    if (amount == "0" and route in ZERO_OK) or (amount == "null" and route in OPTIONAL):
        pytest.skip("allowed here")
    before = everything(db)
    res = post(ledger, route, amount)
    assert res.status_code == 422, res.text
    assert isinstance(res.json()["detail"], str) and len(res.json()["detail"]) < 80
    assert everything(db) == before


@pytest.mark.parametrize("route", ROUTES)
def test_ordinary_amounts_still_work(ledger, route):
    res = post(ledger, route, "42.5")
    assert res.status_code in (200, 201), res.text


@pytest.mark.parametrize("route", ZERO_OK)
def test_paying_for_everyone_else_is_a_share_of_zero(ledger, db, route):
    assert post(ledger, route, "0").status_code == 200
    db.expire_all()
    assert db.get(Transaction, 1).my_share_paise == 0


@pytest.mark.parametrize("change,words", [
    ({"merchant": "  "}, "who was paid"), ({"category": ""}, "category"), ({"category": " "}, "category"),
    ({"transaction_type": "refund"}, "paid (debit) or received (credit)"), ({"transaction_type": ""}, "paid (debit)"),
])
def test_converting_a_message_needs_every_answer(ledger, db, change, words):
    before = everything(db)
    res = ledger.post("/api/v1/ingest/convert-raw/1",
                      json={"amount_inr": 5, "merchant": "Shop", "category": "Grocery", **change})
    assert res.status_code == 422 and words in res.json()["detail"]
    assert everything(db) == before


@pytest.mark.parametrize("kind", ["debit", "credit"])
def test_converting_a_message(ledger, db, kind):
    res = ledger.post("/api/v1/ingest/convert-raw/1", json={
        "amount_inr": 1234.56, "merchant": " Shop ", "category": " Grocery ", "transaction_type": kind})
    assert res.status_code == 200, res.text
    txn = db.query(Transaction).filter(Transaction.raw_message_id == 1).one()
    assert (txn.amount_paise, txn.merchant_clean, txn.category, txn.transaction_type) == (123456, "Shop", "Grocery", kind)
