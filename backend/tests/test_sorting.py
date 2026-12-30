from datetime import datetime

from app.models.transaction import Transaction


def test_list_sorts_by_each_column_across_pages(client, db):
    for day, amount, issuer, category in ((1, 300, "SBI", "Grocery"), (2, 100, "axis", "Food & Dining"), (3, 200, "HDFC", None)):
        db.add(Transaction(source="sms", issuer=issuer, card_type="account", transaction_type="debit",
                           amount_paise=amount * 100, category=category, status="settled",
                           transacted_at_utc=datetime(2026, 12, day)))
    db.commit()

    def amounts(**params):
        return [t["amount_inr"] for t in client.get("/api/v1/transactions", params=params).json()]

    assert amounts() == [200, 100, 300]
    assert amounts(sort="amount", order="asc") == [100, 200, 300]
    assert amounts(sort="account", order="asc") == [100, 200, 300]
    assert amounts(sort="category", order="desc") == [300, 100, 200]
    assert amounts(sort="amount", order="desc", limit=1, offset=1) == [200]
    assert client.get("/api/v1/transactions", params={"sort": "notes"}).status_code == 422


def test_amount_sort_uses_the_users_share_of_a_split(client, db):
    for amount, share in ((1000, 100), (500, None)):
        db.add(Transaction(source="sms", issuer="SBI", card_type="account", transaction_type="debit",
                           amount_paise=amount * 100, status="settled", is_split=share is not None,
                           my_share_paise=share and share * 100, transacted_at_utc=datetime(2026, 12, 1)))
    db.commit()
    rows = client.get("/api/v1/transactions", params={"sort": "amount", "order": "desc"}).json()
    assert [t["amount_inr"] for t in rows] == [500, 1000]
