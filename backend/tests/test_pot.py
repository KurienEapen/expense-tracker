from datetime import datetime

from app.models.transaction import Transaction


def _txn(db, issuer, last4, kind, amount, day, category="Uncategorized", who=None):
    txn = Transaction(source="sms", issuer=issuer, card_type="account", card_last4=last4, transaction_type=kind,
                      amount_paise=amount * 100, merchant_clean=who, category=category, status="settled",
                      needs_review=category == "Uncategorized", transacted_at_utc=datetime(2026, 12, day))
    db.add(txn)
    db.commit()
    return txn


def test_only_my_share_of_a_pooled_payment_counts(client, db):
    sent = _txn(db, "ICICI", "1111", "debit", 1000, 2, "Self Transfer")
    mine = _txn(db, "BankB", "2222", "credit", 1000, 2, "Self Transfer")
    other = _txn(db, "BankB", "2222", "credit", 900, 3, who="Test Relative")
    emi = _txn(db, "BankB", "2222", "debit", 1900, 10, "Self Transfer")
    charge = _txn(db, "BankB", "2222", "debit", 2, 29, "Bills & Utilities")
    summary = lambda: client.get("/api/v1/transactions/summary").json()["total_spend_inr"]
    totals = lambda: client.get("/api/v1/transactions/totals").json()
    assert summary() == 2 and totals()["received_inr"] == 900

    res = client.post("/api/v1/pot-accounts", json={"issuer": "BankB", "card_last4": "2222"})
    assert res.status_code == 200
    for t in (sent, mine, other, emi, charge):
        db.refresh(t)
    assert [sent.category, mine.category, other.category, emi.category, charge.category] == [
        "Loans", "Self Transfer", "Shared Contribution", "Self Transfer", "Bills & Utilities"]
    assert summary() == 1002 and totals()["received_inr"] == 0

    client.delete(f"/api/v1/pot-accounts/{res.json()['id']}")
    db.refresh(sent)
    db.refresh(other)
    assert sent.category == "Self Transfer" and other.category == "Uncategorized" and other.needs_review
