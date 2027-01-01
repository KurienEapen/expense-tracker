from datetime import datetime

from app.models.transaction import Transaction


def test_putting_a_deleted_rule_back_changes_no_entry(client, db):
    txn = Transaction(source="sms", issuer="BankA", card_type="account", card_last4="1111", transaction_type="debit",
                      amount_paise=10000, merchant_clean="Corner Cafe", category="Shopping", status="settled",
                      review_source="auto", needs_review=False, transacted_at_utc=datetime(2026, 11, 3, 8))
    db.add(txn)
    db.commit()
    rule = {"merchant_pattern": "corner cafe", "target_category": "Food & Dining"}
    client.post("/api/v1/rules/merchant", json={**rule, "past_entries": False})
    db.refresh(txn)
    assert txn.category == "Shopping"
    assert [r["category"] for r in client.get("/api/v1/rules/merchant").json()] == ["Food & Dining"]
    client.post("/api/v1/rules/merchant", json=rule)
    db.refresh(txn)
    assert txn.category == "Food & Dining"
