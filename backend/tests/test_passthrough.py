from datetime import datetime

from app.models.transaction import Transaction


def _txn(db, kind, amount, category="Uncategorized"):
    txn = Transaction(source="sms", issuer="HDFC", card_type="account", transaction_type=kind,
                      amount_paise=amount * 100, category=category, status="settled",
                      transacted_at_utc=datetime.utcnow())
    db.add(txn)
    db.commit()
    return txn


def _totals(client):
    data = client.get("/api/v1/transactions/totals").json()
    return data["spent_inr"], data["received_inr"]


def test_money_that_comes_back_in_parts_and_the_rest_written_off(client, db):
    paid = _txn(db, "debit", 5000, "Pass-through")
    back = _txn(db, "credit", 3000)
    item = client.post("/api/v1/pass-through").json()["items"][0]
    client.post(f"/api/v1/pass-through/receipts/{back.id}", json={"item_ids": [item["id"]]})
    assert client.post("/api/v1/pass-through").json()["waiting_inr"] == 2000
    assert _totals(client) == (0, 0)

    client.post(f"/api/v1/pass-through/{item['id']}/write-off", json={"category": "Other"})
    assert client.post("/api/v1/pass-through").json()["items"] == []
    assert _totals(client) == (2000, 0)
    db.refresh(paid)
    assert paid.category == "Other"


def test_a_return_for_an_older_payment_needs_no_match(client, db):
    back = _txn(db, "credit", 700)
    res = client.post(f"/api/v1/pass-through/receipts/{back.id}", json={})
    assert res.json()["items"] == [] and _totals(client) == (0, 0)
    client.post("/api/v1/pass-through/earlier", json={"amount_inr": 900, "note": "Deposit"})
    assert client.post("/api/v1/pass-through").json()["waiting_inr"] == 900
    assert _totals(client) == (0, 0)


def test_changing_the_type_takes_it_off_the_list(client, db):
    paid = _txn(db, "debit", 400, "Pass-through")
    assert client.post("/api/v1/pass-through").json()["waiting_inr"] == 400
    client.post(f"/api/v1/categories/{paid.id}/assign", json={"category": "Other"})
    assert client.post("/api/v1/pass-through").json()["items"] == []
