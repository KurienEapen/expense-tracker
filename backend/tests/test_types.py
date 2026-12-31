from app.parser.engine import parse_message


def test_both_apps_get_the_same_choices(client):
    types = client.get("/api/v1/categories/types").json()
    assert [t["label"] for t in types["received"]] == [
        "Income", "Repayment", "Pass-through", "Shared contribution", "Own transfer", "Card bill payment"]
    assert "Loans" in types["spending"] and "Salary" in types["income"]
    assert "Gifts" in types["spending"]
    assert not {"Transfers", "Repayments", "Investment", "Salary"} & set(types["spending"])


def test_family_support_is_spending_and_never_asks_to_split(client, db):
    from datetime import datetime
    from app.categorizer.catalog import match_catalog_category
    from app.models.transaction import Transaction
    from app.services.people import should_ask_split
    assert "Family Support" in client.get("/api/v1/categories/types").json()["spending"]
    assert match_catalog_category("Priya Sample") is None
    txn = Transaction(source="sms", issuer="SBI", card_type="account", transaction_type="debit",
                      amount_paise=1000000, category="Uncategorized", merchant_clean="Priya Sample",
                      status="settled", transacted_at_utc=datetime(2026, 12, 1))
    db.add(txn)
    db.commit()
    assert should_ask_split(db, txn)
    assert client.post(f"/api/v1/categories/{txn.id}/assign", json={"category": "Family Support"}).status_code == 200
    db.refresh(txn)
    assert txn.category == "Family Support" and not should_ask_split(db, txn)
    totals = client.get("/api/v1/transactions/totals", params={"kind": "spending"}).json()
    assert totals["spent_inr"] == 10000


def test_software_and_tools_is_a_spending_category(client):
    from app.categorizer.catalog import match_catalog_category
    assert "Software & Tools" in client.get("/api/v1/categories/types").json()["spending"]
    assert match_catalog_category("Google Cloud India") == "Software & Tools"
    assert match_catalog_category("Google Play") == "Entertainment & Subscriptions"


def test_an_offer_is_not_money_received():
    assert parse_message("JUPITR", "Grab ₹300 OFF your first hotel booking on every stay.") is None


def test_list_and_totals_filter_by_type(client, db):
    from datetime import datetime
    from app.models.transaction import Transaction
    for kind, amount, category in (("debit", 100, "Uncategorized"), ("debit", 200, "Investment"),
                                   ("credit", 300, "Salary"), ("credit", 400, "Repayments")):
        db.add(Transaction(source="sms", issuer="SBI", card_type="account", transaction_type=kind,
                           amount_paise=amount * 100, category=category, status="settled",
                           transacted_at_utc=datetime(2026, 12, 1)))
    db.commit()
    for value, expected in (("spending", [100]), ("income", [300]), ("Repayments", [400]), ("Investment", [200])):
        rows = client.get("/api/v1/transactions", params={"kind": value}).json()
        assert [t["amount_inr"] for t in rows] == expected
        assert client.get("/api/v1/transactions/totals", params={"kind": value}).json()["count"] == 1


def test_haircuts_are_personal_care(client):
    from app.categorizer.catalog import match_catalog_category
    assert "Personal Care" in client.get("/api/v1/categories/types").json()["spending"]
    for name in ("Sample Unisex Salon", "Sample Barbers", "The Hair Studio"):
        assert match_catalog_category(name) == "Personal Care"
    for name in ("Spar Hypermarket", "Space Movers", "Hairpin Bend Cafe"):
        assert match_catalog_category(name) != "Personal Care"
