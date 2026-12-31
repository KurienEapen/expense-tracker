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

    same = client.get(f"/api/v1/categories/{first.id}/same-merchant").json()
    assert (same["count"], same["suggestion"]) == (1, None)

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


def test_other_entries_from_the_same_name_can_be_viewed(client, db):
    from datetime import datetime
    from app.models.transaction import Transaction
    for day, amount in ((1, 100), (5, 250)):
        db.add(Transaction(source="sms", issuer="HDFC", card_type="credit", transaction_type="debit",
                           amount_paise=amount * 100, merchant_clean="Sample Shop", category="Grocery",
                           status="settled", transacted_at_utc=datetime(2026, 12, day)))
    db.commit()
    newest = db.query(Transaction).filter_by(amount_paise=25000).one()
    other = client.get(f"/api/v1/categories/{newest.id}/same-merchant").json()["entries"]
    assert [(e["date"], e["amount_inr"], e["category"]) for e in other] == [("2026-12-01", 100, "Grocery")]


def test_only_the_picked_entries_change(client, db):
    entries = [_txn("Sample Shop") for _ in range(3)]
    db.add_all(entries)
    db.commit()
    first, picked, left = entries
    res = client.post(f"/api/v1/categories/{first.id}/assign",
                      json={"category": "Gifts", "other_ids": [picked.id, 999999]})
    assert sorted(t["id"] for t in res.json()) == sorted([first.id, picked.id])
    db.expire_all()
    assert left.category == "Uncategorized"


def test_a_remembered_choice_is_shown_and_can_be_forgotten(client, db):
    entry, other = _txn("Sample Traders"), _txn("Sample Traders")
    db.add_all([entry, other])
    db.commit()
    remembered = lambda: client.get(f"/api/v1/categories/{entry.id}/same-merchant").json()["remembered"]
    assign = lambda **body: client.post(f"/api/v1/categories/{entry.id}/assign", json=body)

    assert remembered() is None
    assign(category="Grocery", remember=True)
    assert remembered() == "Grocery"
    # A one-off change leaves it alone
    assign(category="Gifts")
    assert remembered() == "Grocery"
    # Forgetting isn't undone by the shop having the same category on another entry
    other.category, other.review_source = "Grocery", "user"
    db.commit()
    assign(category="Grocery", forget=True)
    assert remembered() is None
