from app.parser.engine import parse_message


def test_money_received_by_upi_is_from_the_sender_not_the_app():
    parsed = parse_message("ICICIT-S", "ICICI Bank Savings Account XX111 is credited with Rs 3000.00 on 30-Dec-26 "
                           "at 14:18:43 for payment received from SAMPLE PERSON via UPI App. UPI Ref. No.: 600000000005.")
    assert (parsed.merchant_clean, parsed.transaction_type, parsed.amount_paise, parsed.issuer) == (
        "Sample Person", "credit", 300000, "ICICI")
