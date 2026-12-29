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
