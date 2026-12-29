"""Non-payments are rejected, money movement is not spending, periods follow IST. All values are made up."""
import json
from datetime import datetime

import pytest

from app.categorizer import money_movement
from app.categorizer.catalog import match_catalog_category
from app.models.raw_message import RawMessage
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
