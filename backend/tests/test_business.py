from datetime import datetime

from app.categorizer.service import apply_categorization_to_transaction
from app.models.transaction import Transaction


def _txn(db, merchant, amount=100, category="Uncategorized"):
    txn = Transaction(source="sms", issuer="HDFC", card_type="credit", transaction_type="debit",
                      amount_paise=amount * 100, merchant_clean=merchant, category=category,
                      status="settled", transacted_at_utc=datetime(2026, 12, 1))
    db.add(txn)
    db.commit()
    return txn


def _business(client, db, txn, name):
    entry = client.post("/api/v1/names", json={"name": name, "kind": "business"}).json()
    client.post("/api/v1/people/link", json={"txn_id": txn.id, "person_id": entry["id"]})
    return entry["id"]


def test_one_business_covers_its_spellings_and_never_owes(client, db):
    one, two = _txn(db, "Zed Foods"), _txn(db, "Zed Cybs")
    other = _txn(db, "Asha Shop")
    zed = _business(client, db, one, "Zed")
    client.post("/api/v1/people/link", json={"txn_id": two.id, "person_id": zed})

    def names(**params):
        rows = client.get("/api/v1/transactions", params=params).json()
        return [t["merchant_clean"] for t in rows]

    assert sorted(names(payee="businesses")) == ["Asha Shop", "Zed Cybs", "Zed Foods"]
    assert names(payee="unmarked") == [] and names(payee="people") == []  # "Shop" paid by card is guessed a business
    assert names(sort="name", order="asc")[0] == "Asha Shop"
    assert client.get("/api/v1/people").json()["people"] == []
    assert client.get("/api/v1/names").json()[0]["payments"] == 2

    refused = client.post(f"/api/v1/splits/{other.id}", json={
        "my_share_inr": 50, "people": [{"person_id": zed, "amount_inr": 50}]})
    assert refused.status_code == 422


def test_default_category_files_new_payments_only(client, db):
    old = _txn(db, "Zed Foods")
    zed = _business(client, db, old, "Zed")
    client.post(f"/api/v1/names/{zed}", json={"default_category": "Grocery"})
    db.refresh(old)
    assert old.category == "Uncategorized"
    new = _txn(db, "Zed Foods")
    apply_categorization_to_transaction(db, new)
    assert new.category == "Grocery" and not new.needs_review


def test_someone_with_a_balance_cannot_become_a_business(client, db):
    pid = client.post("/api/v1/people/opening", json={"name": "Asha", "amount_inr": 100}).json()["id"]
    assert client.post(f"/api/v1/names/{pid}", json={"kind": "business"}).status_code == 422


def test_a_marked_business_can_then_be_given_another_name(client, db):
    txn = _txn(db, "Zed Internation")
    marked = _business(client, db, txn, "Zed Internation")
    fresh = client.post("/api/v1/names", json={"name": "Zed Fashion", "kind": "business"}).json()["id"]
    res = client.post("/api/v1/people/link", json={"txn_id": txn.id, "person_id": fresh})
    assert res.status_code == 200 and res.json()["aliases"] == ["zed internation"]
    assert [n["name"] for n in client.get("/api/v1/names").json()] == ["Zed Fashion"]
    assert marked != fresh
