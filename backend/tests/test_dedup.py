"""A second real purchase must be kept; one purchase reported twice must be merged."""
import json
import time

from app.core.config import settings
from app.core.security import calculate_hmac_signature
from app.models.raw_message import RawMessage
from app.models.transaction import Transaction
from app.parser.reparse import reparse_all

GPAY = "com.google.android.apps.nbu.paisa.user"
MINUTE = 60_000
NOW = int(time.time() * 1000) - 3 * 24 * 60 * MINUTE

def send(client, sender, body, at_ms, source="sms", key=None):
    payload = json.dumps({
        "idempotency_key": key or f"{sender}-{at_ms}-{len(body)}",
        "source": source, "sender": sender, "body": body,
        "received_at_ms": at_ms, "device_tz": "Asia/Kolkata",
    }).encode()
    ts = str(int(time.time()))
    res = client.post("/api/v1/ingest", content=payload, headers={
        "X-Device-Id": settings.BOOTSTRAP_DEVICE_ID, "X-Timestamp": ts,
        "X-Signature": calculate_hmac_signature(settings.BOOTSTRAP_DEVICE_SECRET, ts, payload),
        "Content-Type": "application/json",
    })
    assert res.status_code == 200
    return res.json()

def notify(client, body, at_ms):
    return send(client, GPAY, body, at_ms, source="notification")

def count(db):
    return db.query(Transaction).count()

def upi_debit(ref, payee="CHAI POINT", amount="20.00"):
    return (f"ICICI Bank Acct XX111 debited for Rs {amount} on 02-Oct-26; {payee} credited. "
            f"UPI:{ref}. Call 18000000 for dispute.")

# --- Second real purchases are kept ---

def test_same_short_text_again_later_is_a_new_purchase(client, db):
    body = "Rs.20.00 spent on HDFC Bank Card xx1234 at CHAI POINT"
    send(client, "HDFCBK", body, NOW)
    assert send(client, "HDFCBK", body, NOW + 4 * MINUTE)["status"] == "stored"
    assert send(client, "HDFCBK", body, NOW + 2 * 24 * 60 * MINUTE)["status"] == "stored"
    assert count(db) == 3

def test_client_key_bucketed_by_old_app_builds_does_not_hide_a_purchase(client, db):
    body = "Rs.20.00 spent on HDFC Bank Card xx1234 at CHAI POINT"
    send(client, "HDFCBK", body, NOW, key="same-bucket")
    send(client, "HDFCBK", body, NOW + 3 * MINUTE, key="same-bucket")
    assert count(db) == 2

def test_same_amount_and_payee_seconds_apart_with_different_references(client, db):
    for i, ref in enumerate(["900000000001", "900000000002", "900000000003"]):
        send(client, "ICICIT-S", upi_debit(ref, amount="1.00"), NOW + i * 10_000)
    assert count(db) == 3

def test_two_purchases_each_reported_by_sms_and_notification(client, db):
    text = "Dear Customer, Acct XX111 is credited with Rs 111.00 on 03-Oct-26 from SAMPLE PAYER. UPI:{}-ICICI Bank."
    send(client, "ICICIT-S", text.format("900000000004"), NOW)
    send(client, "ICICIT-S", text.format("900000000005"), NOW + MINUTE)
    notify(client, ": Sample Payer paid you ₹111.00!", NOW + 1000)
    notify(client, ": Sample Payer paid you ₹111.00", NOW + MINUTE + 1000)
    assert count(db) == 2

def test_two_notifications_from_one_app_are_two_payments(client, db):
    notify(client, ": Sample Payer paid you ₹50.00!", NOW)
    notify(client, ": Sample Payer paid you ₹50.00", NOW + MINUTE)
    assert count(db) == 2

def test_same_amount_at_different_merchants_is_not_merged(client, db):
    send(client, "PLUXEE-S", "Rs. 25.00 spent from Pluxee Meal wallet, card no.xx0000 on 4-10-2026 12:58:33 at SWIGGY . Avl bal Rs.100.00.", NOW)
    send(client, "HSBCIN-S", "HSBC Credit Card xx0000 used at MC DONALDS for INR 25.00 on 04/10/26. Avl limit INR 1000.00", NOW + 5000)
    assert count(db) == 2

# --- One purchase reported twice is merged ---

def test_resent_and_backfilled_copies_are_stored_once(client, db):
    body = "Rs.20.00 spent on HDFC Bank Card xx1234 at CHAI POINT"
    send(client, "HDFCBK", body, NOW + 2159)
    assert send(client, "HDFCBK", body, NOW + 2159)["status"] == "duplicate"
    assert send(client, "HDFCBK-S", body, NOW)["status"] == "duplicate"
    assert count(db) == 1

def test_late_backfill_of_a_text_with_a_reference_is_stored_once(client, db):
    send(client, "ICICIT-S", upi_debit("900000000006"), NOW)
    assert send(client, "ICICIT-S", upi_debit("900000000006"), NOW + 3 * 60 * MINUTE)["status"] == "duplicate"
    assert count(db) == 1

def test_bank_sms_and_payment_notification_merge(client, db):
    send(client, "ICICIT-S", "Dear Customer, Acct XX111 is credited with Rs 1111.11 on 08-Oct-26 from Sample R K. UPI:900000000007-ICICI Bank.", NOW)
    res = notify(client, ": Sample Kumar paid you ₹1,111.11!", NOW + 2000)
    assert res["status"] == "duplicate"
    assert res.get("parsed_transaction_id") is None  # the phone must not prompt twice
    assert count(db) == 1
    listed = client.get("/api/v1/raw-messages").json()
    assert all(m["is_parsed"] for m in listed) and len(listed) == 2

def test_notification_arriving_before_the_sms_merges(client, db):
    notify(client, ": Sample Payer paid you ₹111.00!", NOW)
    send(client, "ICICIT-S", "Dear Customer, Acct XX111 is credited with Rs 111.00 on 03-Oct-26 from SAMPLE PAYER. UPI:900000000004-ICICI Bank.", NOW + 3000)
    assert count(db) == 1

def test_two_banks_quoting_one_reference_merge(client, db):
    send(client, "HSBCIN-S", "HSBC: your NEFT transaction with reference number HSBCN00000000001 for INR 5,000.00 has been credited to the ICIC A/c XXXX1111 on 01-10-2026 at 10:06:25 .", NOW)
    send(client, "ICICIT-S", "ICICI Bank Account XX111 credited:Rs. 5,000.00 on 01-Oct-26. Info NEFT-HSBCN00000000001-MR ABC. Available Balance is Rs. 12,345.67.", NOW + 30 * MINUTE)
    assert count(db) == 1

def test_reparse_does_not_resurrect_merged_reports(client, db):
    send(client, "ICICIT-S", "Dear Customer, Acct XX111 is credited with Rs 111.00 on 03-Oct-26 from SAMPLE PAYER. UPI:900000000004-ICICI Bank.", NOW)
    notify(client, ": Sample Payer paid you ₹111.00!", NOW + 1000)
    reparse_all(db)
    reparse_all(db)
    assert count(db) == 1
    assert db.query(RawMessage).filter(RawMessage.merged_into_txn_id.isnot(None)).count() == 1

def test_two_senders_stating_the_same_balance_merge(client, db):
    send(client, "PINEIB-S", "Dear Customer, payment of INR 25.00 using Blinkit Gift Card balance is successful. Updated balance: INR 91. - Pine Labs", NOW)
    send(client, "BLNKIT-S", "Payment of Rs. 25.00 from Blinkit Money Balance is successful. Updated balance: Rs. 91.00. -blinkit", NOW + 7000)
    assert count(db) == 1

def test_nothing_before_december_first_ist_is_ingested(client, db):
    start = 1796063400000  # 2026-12-01 00:00:00 IST
    body = "Rs.20.00 spent on HDFC Bank Card xx1234 at CHAI POINT"
    assert send(client, "HDFCBK", body, start - MINUTE)["status"] == "ignored"
    assert send(client, "HDFCBK", body, start + MINUTE)["status"] == "stored"
    assert count(db) == 1
