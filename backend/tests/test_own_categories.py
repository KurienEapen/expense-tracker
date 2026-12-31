from datetime import datetime

from app.models.category_budget import CategoryBudget
from app.models.custom_category import CustomCategory
from app.models.merchant_rule import MerchantRule
from app.models.transaction import Transaction


def _txn(db, category="Uncategorized", who="Sample Shop"):
    txn = Transaction(source="sms", issuer="BankA", card_type="credit", transaction_type="debit", amount_paise=10000,
                      merchant_clean=who, merchant_raw=who, category=category, status="settled",
                      needs_review=category == "Uncategorized", transacted_at_utc=datetime(2026, 12, 1, 8))
    db.add(txn)
    db.commit()
    return txn


def _add(client, name):
    return client.post("/api/v1/categories", json={"name": name})


def _spending(client):
    return client.get("/api/v1/categories/types").json()["spending"]


def test_a_new_category_cannot_repeat_a_name(client, db):
    assert _add(client, "  Pet   Care ").json()["name"] == "Pet Care"
    assert _spending(client)[-2:] == ["Pet Care", "Other"]
    for name in ("pet care", "GROCERY", "health and medical", "Salary", "other", "Uncategorized", "Donation",
                 "Set Aside", "Own transfer", "Spending", "Food", "groceries", "x", "&&", "", "y" * 41):
        assert _add(client, name).status_code == 400, name
    assert _add(client, "Food").json()["detail"] == "“Food” already means Food & Dining"
    assert db.query(CustomCategory).count() == 1


def test_built_in_categories_stay(client, db):
    # Added by hand before it was built in
    old = CustomCategory(name="Donation")
    db.add(old)
    db.commit()
    assert _spending(client).count("Donation") == 1
    assert client.get("/api/v1/categories/custom").json() == []
    assert client.delete(f"/api/v1/categories/custom/{old.id}", params={"move_to": "Other"}).status_code == 409
    assert "Donation" in _spending(client)


def test_deleting_a_category_moves_what_used_it(client, db):
    unused, pets = _add(client, "Hobbies").json(), _add(client, "Pets").json()
    assert client.delete(f"/api/v1/categories/custom/{unused['id']}").status_code == 200
    mine, other = _txn(db), _txn(db, "Fuel", "Sample Pump")
    client.post(f"/api/v1/categories/{mine.id}/assign", json={"category": "pets", "remember": True})
    db.add_all([CategoryBudget(category="Pets", budget_limit_paise=100000)])
    db.commit()
    [listed] = client.get("/api/v1/categories/custom").json()
    assert (listed["entries"], listed["used"]) == (1, True)

    drop = lambda **q: client.delete(f"/api/v1/categories/custom/{pets['id']}", params=q)
    for bad in ({}, {"move_to": "Pets"}, {"move_to": "Nowhere"}, {"move_to": "Self Transfer"}):
        assert drop(**bad).status_code == 409
    db.expire_all()
    assert mine.category == "Pets"  # refused, so nothing moved
    assert drop(move_to="Other").json()["moved"] == 1
    db.expire_all()
    assert (mine.category, other.category) == ("Other", "Fuel")
    assert db.query(MerchantRule).one().category == "Other"
    assert db.query(CategoryBudget).count() == 0
    assert "Pets" not in _spending(client)


def test_an_entry_only_takes_a_category_that_exists(client, db):
    txn, old = _txn(db), _txn(db, "Bygone")
    assign = lambda t, c: client.post(f"/api/v1/categories/{t.id}/assign", json={"category": c})
    assert assign(txn, "Grocerry").status_code == 422
    assert assign(txn, "grocery").json()[0]["category"] == "Grocery"
    assert assign(old, "Bygone").status_code == 200  # saved again as it was
