from datetime import datetime, timedelta

from app.models.raw_message import RawMessage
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


def _message(db, body, when, txn=None):
    message = RawMessage(idempotency_key=body[:60], source="sms", sender="BANKB", body=body, received_at_ms=0,
                         received_at_utc=when, device_id="test")
    db.add(message)
    db.flush()
    if txn:
        txn.raw_message_id = message.id
    db.commit()


def test_a_shared_account_shows_its_balance_and_who_paid(client, db):
    _txn(db, "ICICI", "1111", "debit", 1000, 2, "Self Transfer")
    mine = _txn(db, "BankB", "2222", "credit", 1000, 2, "Self Transfer")
    other = _txn(db, "BankB", "2222", "credit", 900, 3, who="Test Relative")
    client.post("/api/v1/pot-accounts", json={"issuer": "BankB", "card_last4": "2222"})
    shown = lambda: client.get("/api/v1/pot-accounts").json()["pots"][0]
    assert shown()["balance"] is None and shown()["next_payment"] is None

    _message(db, "A/c xx2222 credited by Rs. 1,000.00. A/c Bal is Rs. 4,000.50CR", datetime(2026, 12, 2), mine)
    _message(db, "A/c xx2222 credited by Rs. 900.00. A/c Bal is Rs. 4,900.50CR and AVL Bal is Rs.4,900.50", datetime(2026, 12, 3), other)
    assert shown()["balance"] == {"amount_inr": 4900.5, "on": "2026-12-03", "entries_since": 0, "may_be_less": True}

    # A charge is not the shared payment; the payment itself is
    charge = _txn(db, "BankB", "2222", "debit", 2, 5, "Bills & Utilities", "SMS charges")
    assert shown()["balance"]["amount_inr"] == 4898.5 and shown()["balance"]["may_be_less"]
    emi = _txn(db, "BankB", "2222", "debit", 1900, 10, "Self Transfer", "Own account 3333")
    emi.notes = "December"
    db.commit()
    pot = shown()
    assert pot["balance"]["amount_inr"] == 2998.5 and not pot["balance"]["may_be_less"]
    assert (pot["in_inr"], pot["out_inr"]) == (1900, 1902)
    assert [(p["name"], p["amount_inr"], p["months"]) for p in pot["people"]] == [
        ("You", 1000, ["2026-12"]), ("Test Relative", 900, ["2026-12"])]
    assert [(p["id"], p["name"], p["category"], p["notes"]) for p in pot["payouts"]] == [
        (emi.id, "Loan payment", "Loans", "December"), (charge.id, "SMS charges", "Bills & Utilities", None)]

    # A balance the bank sent just now is taken as it is
    _message(db, "A/c xx2222 credited by Rs. 5.00. A/c Bal is Rs. 3,003.50CR", datetime.utcnow(),
             fresh := _txn(db, "BankB", "2222", "credit", 5, 28, who="Test Relative"))
    fresh.transacted_at_utc = datetime.utcnow()
    db.commit()
    assert shown()["balance"]["amount_inr"] == 3003.5 and not shown()["balance"]["may_be_less"]

    # The instalment due is shown only for the loan this account pays, and only until it is due
    now = datetime.utcnow()
    due = lambda days: (now + timedelta(days=days)).strftime("%d/%m/%Y")
    text = "Your loan installment for a/c no: XXXXXXX{} of Rs.{}( plus interest for Non-EMI )is due on {}.please pay"
    _message(db, text.format("4444", "50.00", due(9)), now)
    assert shown()["next_payment"] is None
    _message(db, text.format("3333", "1,950.00", due(9)), now - timedelta(days=2))
    assert shown()["next_payment"]["amount_inr"] == 1950
    _message(db, text.format("3333", "1,960.00", due(-3)), now - timedelta(days=1))
    assert shown()["next_payment"] is None
