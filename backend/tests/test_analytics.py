from datetime import datetime
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.models.transaction import Transaction

def test_monthly_trends_analytics_endpoint(client, db: Session):
    # Seed mock debit transactions across two different months
    t1 = Transaction(
        source="sms_ingest",
        issuer="HDFC",
        card_type="credit_card",
        transaction_type="debit",
        amount_paise=250000,  # ₹2500
        currency="INR",
        merchant_raw="SWIGGY BANGALORE",
        merchant_clean="Swiggy",
        category="Food & Dining",
        transacted_at_utc=datetime(2026, 9, 15, 12, 0, 0),
        status="parsed"
    )
    t2 = Transaction(
        source="sms_ingest",
        issuer="ICICI",
        card_type="credit_card",
        transaction_type="debit",
        amount_paise=500000,  # ₹5000
        currency="INR",
        merchant_raw="AMAZON INDIA",
        merchant_clean="Amazon",
        category="Shopping & E-Commerce",
        transacted_at_utc=datetime(2026, 9, 20, 15, 0, 0),
        status="parsed"
    )
    t3 = Transaction(
        source="sms_ingest",
        issuer="HDFC",
        card_type="credit_card",
        transaction_type="debit",
        amount_paise=400000,  # ₹4000
        currency="INR",
        merchant_raw="SWIGGY BANGALORE",
        merchant_clean="Swiggy",
        category="Food & Dining",
        transacted_at_utc=datetime(2026, 10, 1, 10, 0, 0),
        status="parsed"
    )

    db.add_all([t1, t2, t3])
    db.commit()

    response = client.get("/api/v1/analytics/monthly-trends")
    assert response.status_code == 200
    data = response.json()

    assert "cumulative_spend_inr" in data
    assert data["cumulative_spend_inr"] >= 11500.0
    assert len(data["monthly_totals"]) >= 2

    # Check overall category distribution
    assert len(data["overall_category_distribution"]) > 0

    # Insights exist
    assert len(data["insights"]) > 0


def test_spending_breakdown_counts_only_spending_and_compares_months(client, db: Session):
    def debit(day, month, paise, category, merchant="Swiggy", **extra):
        return Transaction(
            source="sms_ingest", issuer="HDFC", card_type="credit_card", transaction_type="debit",
            amount_paise=paise, currency="INR", merchant_raw=merchant, merchant_clean=merchant,
            category=category, transacted_at_utc=datetime(2025, month, day, 6, 0, 0),
            status="parsed", **extra)

    db.add_all([
        debit(3, 3, 100000, "Food & Dining"),
        debit(4, 4, 40000, "Food & Dining"),
        debit(5, 4, 90000, "Uncategorized", merchant="Transaction"),
        debit(6, 4, 80000, "Grocery", is_split=True, my_share_paise=20000),
        debit(7, 4, 500000, "Card Bill Payment"),
    ])
    db.commit()

    data = client.get("/api/v1/analytics/spending?month=2025-04").json()

    assert data["previous"] == "2025-03" and data["running"] is False
    april = data["months"][-1]
    assert april["total"] == 1500.0  # own share of the split, no card bill
    assert april["moved"] == {"Card Bill Payment": 5000.0}
    assert data["daily"]["current"][-1] == 1500.0 and data["daily"]["previous"][-1] == 1000.0
    food = next(r for r in data["category_change"] if r["category"] == "Food & Dining")
    assert (food["current"], food["previous"]) == (400.0, 1000.0)
    assert data["category_change"][-1]["category"] == "Uncategorized"
    assert data["merchants"][0]["name"] == "No merchant name"


def test_not_counted_as_spending_rows_match_their_lists(client, db: Session):
    def entry(paise, kind):
        return Transaction(
            source="sms_ingest", issuer="HDFC", card_type="credit_card", transaction_type=kind,
            amount_paise=paise, currency="INR", merchant_clean="Card", category="Card Bill Payment",
            transacted_at_utc=datetime(2025, 4, 5, 6, 0, 0), status="parsed")

    db.add_all([entry(1000, "debit"), entry(2000, "debit"), entry(3000, "credit")])
    db.commit()

    dates = {"from": "2025-04-01", "to": "2025-04-30"}
    row = client.get("/api/v1/transactions/summary", params=dates).json()["movements"][0]
    params = {**dates, "kind": row["category"], "transaction_type": "debit"}
    assert client.get("/api/v1/transactions/totals", params=params).json()["count"] == row["count"] == 2
    listed = client.get("/api/v1/transactions", params=params).json()
    assert sum(t["amount_inr"] for t in listed) == row["amount_inr"] == 30.0


def test_each_top_merchant_opens_exactly_its_own_entries(client, db: Session):
    def debit(paise, clean, raw=None, notes=None):
        return Transaction(
            source="sms_ingest", issuer="HDFC", card_type="credit_card", transaction_type="debit",
            amount_paise=paise, currency="INR", merchant_raw=raw, merchant_clean=clean, notes=notes,
            category="Food & Dining", transacted_at_utc=datetime(2025, 4, 5, 6, 0, 0), status="parsed")

    db.add_all([
        debit(1000, "Swiggy"), debit(2000, " swiggy "), debit(4000, "Swiggy Instamart"),
        debit(8000, "Cafe", notes="not Swiggy"), debit(16000, "Transaction", raw="BIL*NEFT*X"),
        debit(32000, "Transaction"), debit(64000, None),
    ])
    db.commit()

    merchants = client.get("/api/v1/analytics/spending?month=2025-04").json()["merchants"]
    assert len(merchants) == 5
    for m in merchants:
        params = {"merchant": m["name"], "kind": "spending", "from": "2025-04-01", "to": "2025-04-30"}
        totals = client.get("/api/v1/transactions/totals", params=params).json()
        assert (totals["count"], totals["spent_inr"]) == (m["count"], m["amount"])
        assert len(client.get("/api/v1/transactions", params=params).json()) == m["count"]
