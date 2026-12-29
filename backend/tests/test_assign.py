from datetime import datetime

from app.models.merchant_rule import MerchantRule
from app.models.transaction import Transaction


def _txn(merchant, paise=10000, kind="debit"):
    return Transaction(
        source="sms_ingest", issuer="HDFC", card_type="bank_account", transaction_type=kind,
        amount_paise=paise, currency="INR", merchant_raw=merchant, merchant_clean=merchant,
        category="Uncategorized", needs_review=True, status="parsed",
        transacted_at_utc=datetime(2025, 3, 5, 6, 0, 0))


def test_assign_changes_only_what_was_asked(client, db):
    first, second, credit = _txn("Corner Shop"), _txn("corner shop"), _txn("Corner Shop", kind="credit")
    db.add_all([first, second, credit])
    db.commit()

    assert client.get(f"/api/v1/categories/{first.id}/same-merchant").json() == {"count": 1, "suggestion": None}

    res = client.post(f"/api/v1/categories/{first.id}/assign", json={"category": "Grocery"})
    assert [t["id"] for t in res.json()] == [first.id]
    db.expire_all()
    assert second.category == "Uncategorized" and db.query(MerchantRule).count() == 0

    res = client.post(f"/api/v1/categories/{first.id}/assign",
                      json={"category": "Investment", "apply_to_others": True, "remember": True})
    assert len(res.json()) == 2
    db.expire_all()
    assert second.category == "Investment" and credit.category == "Uncategorized"
    assert db.query(MerchantRule).one().category == "Investment"
    assert client.get("/api/v1/transactions/totals").json()["spent_inr"] == 0


def test_assign_uncategorized_goes_back_to_review_and_unnamed_has_no_others(client, db):
    a, b = _txn("Transaction"), _txn("Transaction")
    db.add_all([a, b])
    db.commit()
    res = client.post(f"/api/v1/categories/{a.id}/assign",
                      json={"category": "Uncategorized", "apply_to_others": True, "remember": True})
    assert len(res.json()) == 1 and res.json()[0]["needs_review"] is True
    assert db.query(MerchantRule).count() == 0
    assert client.post("/api/v1/categories/999999/assign", json={"category": "Fuel"}).status_code == 404


def test_last_pick_is_suggested_but_not_applied(client, db):
    first, later = _txn("Mr Sample Payee"), _txn("Mr Sample Payee")
    db.add_all([first, later])
    db.commit()
    client.post(f"/api/v1/categories/{first.id}/assign", json={"category": "Food & Dining"})

    [waiting] = client.get("/api/v1/categories/unreviewed").json()
    assert waiting["id"] == later.id and waiting["category"] == "Uncategorized"
    assert waiting["suggested_category"] == "Food & Dining"
    assert db.query(MerchantRule).count() == 0
