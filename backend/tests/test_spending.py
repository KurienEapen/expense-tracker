"""Non-payments are rejected, money movement is not spending, periods follow IST. All values are made up."""
import json
from datetime import datetime

import pytest

from app.categorizer import money_movement
from app.categorizer.catalog import match_catalog_category
from app.models.raw_message import RawMessage
from app.models.transaction import Transaction
from app.models.tag import Tag
from app.services.tag_service import get_tag_summary
from app.parser.engine import parse_message
from app.parser.reparse import reparse_raw_message

NOW = datetime(2026, 12, 10, 12, 0, 0)

def ingest(db, body, sender="VM-ICICIT-S", received=NOW):
    ms = int((received - datetime(1970, 1, 1)).total_seconds() * 1000)
    raw = RawMessage(idempotency_key=f"{ms}-{len(body)}-{sender}", source="sms", sender=sender, body=body,
                     received_at_ms=ms, received_at_utc=received, device_id="test")
    db.add(raw)
    db.commit()
    return reparse_raw_message(db, raw)

@pytest.fixture
def own(tmp_path, monkeypatch):
    path = tmp_path / "own.json"
    path.write_text(json.dumps({"names": ["SAMPLE OWNER"], "accounts": ["222"]}))
    monkeypatch.setenv("OWN_ACCOUNTS_FILE", str(path))
    money_movement.own_accounts.cache_clear()
    yield
    money_movement.own_accounts.cache_clear()

@pytest.mark.parametrize("body", [
    "OTP: [REDACTED] for INR 210.00 at SAMPLE SHOP on HSBC Credit Card ending with 1111. Valid 5 mins.",
    "123456 is the OTP for Trxn. of INR 190.00 at SAMPLE with your credit card ending 1111.",
    "Premium of Rs. 500.00/- for policy no. 000 with Direct Debit is due on 22/12/2026.",
    "Pay Total Amount Due of Rs 800.00 or Minimum Amount Due of Rs 90.00 by 30-Nov-26.",
    "You have received a request to set up Autopay of up to Rs 9,000.00. Tap to view details.",
    "ICICI Bank SAVINGS Account XX111 will be debited for Rs 91.00 on 04-Dec-26 towards Autopay.",
    "Effective 15-01-27, SMS alerts for transactions upto INR 500 will be discontinued.",
    "SAMPLEBROKER on 28-11-2026 reported your Fund bal Rs.12.000 & Securities bal 0.000.",
    "Your account has been credited with up to Rs.300 off. Use code SAMPLE.",
    "Pay your bill now and get flat Rs.500 cashback on your card.",
])
def test_non_payments_are_not_transactions(body):
    assert parse_message("ICICIT", body, NOW) is None

def test_card_bill_cash_and_investment_are_not_spending(db):
    cred = ingest(db, "ICICI Bank Acct XX111 debited for Rs 700.00 on 10-Dec-26; CRED credited. UPI:600000000011.")
    cash = ingest(db, "ICICI Bank Acc XX111 debited Rs. 1,000.00 on 10-Dec-26 NFS*CASH WDL*. Avb Bal Rs. 5,000.00.")
    invest = ingest(db, "ICICI Bank Acc XX111 debited Rs. 2,000.00 on 10-Dec-26 InfoACH*SAMPLE MUTUAL FUND.Avl Bal Rs. 3,000.00.")
    assert [t.category for t in (cred, cash, invest)] == ["Card Bill Payment", "Cash Withdrawal", "Investment"]
    assert not any(t.needs_review for t in (cred, cash, invest))

def test_both_halves_of_an_own_transfer_are_marked(db, own):
    out = ingest(db, "ICICI Bank Acc XX111 debited Rs. 1,500.00 on 10-Dec-26 InfoBIL*NEFT*AB1.Avl Bal Rs. 9.00.")
    into = ingest(db, "Your A/c No xxxx9999 has been credited by Rs. 1,500.00 on 10-DEC-2026 NEFT SAMPLE OWNER.",
                  sender="VA-MAHABK-S")
    db.refresh(out)
    assert out.category == into.category == "Self Transfer"

def test_payment_to_someone_else_is_spending(db, own):
    t = ingest(db, "ICICI Bank Acct XX111 debited for Rs 75.00 on 10-Dec-26; SOMEONE ELSE credited. UPI:600000000012.")
    assert t.category != "Self Transfer" and t.merchant_clean == "Someone Else"

def test_short_keywords_only_match_whole_words():
    for name in ["Vijaya Stores", "Marthoma Church", "Messi Sports"]:
        assert match_catalog_category(name) is None
    assert match_catalog_category("Starbucks") == "Food & Dining"

def test_summary_leaves_out_movement_and_respects_the_ist_period(client, db):
    # 23:00 UTC on 30 November is already 1 December in India
    ingest(db, "Rs.80.00 debited to your Edge CSB Bank RuPay Credit Card ending 1111 on 12/1/26, 4:30 AM",
           sender="JTEDGE", received=datetime(2026, 11, 30, 23, 0))
    ingest(db, "ICICI Bank Acct XX111 debited for Rs 700.00 on 10-Dec-26; CRED credited. UPI:600000000013.")
    december = client.get("/api/v1/transactions/summary?from=2026-12-01&to=2026-12-31").json()
    assert december["total_spend_inr"] == 80.0
    assert [(m["category"], m["amount_inr"]) for m in december["movements"]] == [("Card Bill Payment", 700.0)]
    november = client.get("/api/v1/transactions/summary?from=2026-11-01&to=2026-11-30").json()
    assert november["total_transactions_count"] == 0

@pytest.mark.parametrize("body", [
    "Rs.250.00 debited from A/c XX111 at SAMPLE SHOP. Never share your OTP. OTP for any request is private.",
    "Rs.250.00 spent on card XX1111 at SAMPLE SHOP. Your total amount due is Rs 900.",
    "Rs.250.00 debited from A/c XX111. SMS alerts upto Rs 500 will stop from 7 Jan.",
])
def test_a_footer_does_not_hide_a_real_payment(body):
    assert parse_message("HDFCBK", body, NOW).amount_paise == 25000

def test_amount_alone_never_pairs_a_payment_that_names_someone(db, own):
    ingest(db, "Your A/c No xxxx9999 has been credited by Rs. 1,500.00 on 10-DEC-2026 NEFT SAMPLE OWNER.", sender="VA-MAHABK-S")
    paid = ingest(db, "ICICI Bank Acct XX111 debited for Rs 1500.00 on 10-Dec-26; LANDLORD credited. UPI:600000000021.")
    assert paid.category != "Self Transfer"

def test_rereading_keeps_what_the_user_typed(db):
    t = ingest(db, "ICICI Bank Acct XX111 debited for Rs 75.00 on 10-Dec-26; SOMEONE credited. UPI:600000000022.")
    t.merchant_clean, t.review_source = "Typed Name", "user_converted"
    db.commit()
    assert reparse_raw_message(db, t.raw_message).merchant_clean == "Typed Name"

def test_budget_counts_only_this_month_and_own_share(client, db):
    now = datetime.utcnow()
    for when, share in [(now, 4000), (datetime(2020, 1, 15), None)]:
        db.add(Transaction(source="sms", issuer="X", card_type="account", transaction_type="debit",
                           amount_paise=10000, category="Grocery", transacted_at_utc=when, status="settled",
                           is_split=share is not None, my_share_paise=share))
    db.commit()
    client.post("/api/v1/budgets", json={"category": "Grocery", "budget_limit_inr": 500})
    budget = [b for b in client.get("/api/v1/budgets").json() if b["category"] == "Grocery"][0]
    assert budget["spent_inr"] == 40.0

def test_statement_upload_reads_only_the_uploaded_lines(client, db):
    old = ingest(db, "ICICI Bank Acct XX111 debited for Rs 75.00 on 10-Dec-26; SOMEONE credited. UPI:600000000023.")
    old.merchant_clean = "Edited"
    db.commit()
    res = client.post("/api/v1/parser/upload-statement", files={"file": ("a.csv", b"05/11/2026,SAMPLE,450.00\n")}).json()
    db.refresh(old)
    assert res["ingested_count"] == 0 and old.merchant_clean == "Edited"

def test_other_websites_get_no_cors_permission(client):
    res = client.get("/api/v1/transactions", headers={"Origin": "http://elsewhere.example"})
    assert "access-control-allow-origin" not in res.headers

def test_csv_export_defuses_formulas(client, db):
    db.add(Transaction(source="sms", issuer="X", card_type="account", transaction_type="debit", amount_paise=100,
                       merchant_clean="=1+1", transacted_at_utc=NOW, status="settled"))
    db.commit()
    assert "'=1+1" in client.get("/api/v1/transactions/export/csv").text

def test_trip_total_leaves_out_card_bills(db):
    tag = Tag(name="Sample Trip")
    for category in ["Grocery", "Card Bill Payment"]:
        tag.transactions.append(Transaction(source="sms", issuer="X", card_type="account", transaction_type="debit",
                                            amount_paise=10000, category=category, transacted_at_utc=NOW, status="settled"))
    db.add(tag)
    db.commit()
    assert get_tag_summary(db, tag)["total_spend_inr"] == 100.0

@pytest.mark.parametrize("sender, body", [
    ("HSBCIM", "Dear Customer, we have received a payment of INR 900 for credit card ending 1111 on 10-DEC-26."),
    ("ICICIT", "Payment of Rs 900.00 has been received on your ICICI Bank Credit Card XX1111 through BBPS on 10-DEC-26."),
    ("JTEDGE", "Your payment of Rs 900.00  for your Edge CSB Bank RuPay Credit Card was successful."),
])
def test_card_payment_receipts_are_not_income(db, sender, body):
    t = ingest(db, body, sender=sender)
    assert (t.transaction_type, t.category) == ("credit", "Card Bill Payment")

def test_upi_debit_without_a_currency_sign_is_spending(db):
    t = ingest(db, "Dear UPI user A/C X1111 debited by 40.00 on date 05Dec26 trf to SAMPLE TRUST Refno 600000000041 If not u? call-18000000", sender="AD-SBIUPI-S")
    assert (t.amount_paise, t.transaction_type, t.merchant_clean, t.card_last4) == (4000, "debit", "Sample Trust", "1111")

def test_list_totals_follow_the_date_and_search_filters(client, db):
    ingest(db, "ICICI Bank Acct XX111 debited for Rs 75.00 on 10-Dec-26; SOMEONE ELSE credited. UPI:600000000021.")
    ingest(db, "ICICI Bank Acct XX111 debited for Rs 700.00 on 10-Dec-26; CRED credited. UPI:600000000022.")
    ingest(db, "ICICI Bank Acct XX111 debited for Rs 40.00 on 09-Dec-26; OTHER PLACE credited. UPI:600000000023.",
           received=datetime(2026, 12, 9, 12, 0, 0))
    day = client.get("/api/v1/transactions/totals?from=2026-12-10&to=2026-12-10").json()
    # the card bill is listed but is not spending
    assert (day["count"], day["spent_inr"], day["first_date"]) == (2, 75.0, "2026-12-09")
    found = client.get("/api/v1/transactions/totals?search=other+place").json()
    assert (found["count"], found["spent_inr"]) == (1, 40.0)
