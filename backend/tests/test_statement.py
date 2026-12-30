"""Statement import: see first, add once, take back. All names, numbers and amounts are made up."""
import json
from datetime import datetime, timedelta

import pytest

from app.categorizer import money_movement
from app.models.people import Person
from app.models.raw_message import RawMessage
from app.models.tag import Tag
from app.models.transaction import Transaction
from app.parser.reparse import reparse_all, reparse_raw_message
from app.services import people
from app.services import statement as svc

BANK, CARD = "ICICI|111", "HDFC|1234"

# Debit and credit in separate columns, below lines that hold personal details
BANK_FILE = """Account Holder,ASHA SAMPLE,,,,
Address,"12, SAMPLE ROAD
SAMPLE CITY 560001",,,,
Account Number,000001230111,,,,
Date from 01/11/2026 to 30/11/2026,,,,,

S No.,Value Date,Transaction Date,Transaction Remarks,Withdrawal Amount (INR ),Deposit Amount (INR ),Balance (INR )
1,05/11/2026,05/11/2026,UPI/600000000001/SAMPLE TRADERS/sample@ybl/SAMPLE BANK,"1,450.50",0.00,"98,549.50"
2,06/11/2026,06/11/2026,UPI/600000000002/PRIYA SAMPLE/priya@ybl/SAMPLE BANK,0.00,500.00,"99,049.50"
3,07/11/2026,07/11/2026,SAMPLE CAFE,63.00,0.00,"98,986.50"
4,07/11/2026,07/11/2026,SAMPLE CAFE,63.00,0.00,"98,923.50"
5,25/10/2026,25/10/2026,OLD SHOP,10.00,0.00,"98,913.50"
6,25/11/2099,25/11/2099,LATER SHOP,10.00,0.00,"98,903.50"
7,09/11/2026,09/11/2026,BROKEN,12x.00,0.00,"98,903.50"
Legends Used in Account Statement,,,,,,
"""

# One amount with a Dr/Cr column, and a second Dr/Cr column that belongs to the balance
MARKED_FILE = """Sl. No.;Transaction Date;Value Date;Description;Chq / Ref No.;Amount;Dr / Cr;Balance;Dr / Cr
1;05-Nov-26;05-Nov-26;UPI/SAMPLE TRADERS/600000000001/UPI;UPI-600000000001;1,450.50;DR;98,549.50;CR
2;6 Nov 2026;6 Nov 2026;UPI/PRIYA SAMPLE/600000000002/UPI;UPI-600000000002;500.00;CR;99,049.50;CR
3;2026-11-07;2026-11-07;SAMPLE CAFE;;63.00;;98,986.50;CR
"""

# A card: only money coming back carries a mark
CARD_FILE = """Card No:\t4160XXXXXXXX1234
Date\tTransaction Description\tAmount (in Rs.)
05/11/2026 14:33:12\tSAMPLE MART\t2,499.00
06/11/2026\tPAYMENT RECEIVED - THANK YOU\t9,000.00 Cr
07/11/2026\tSAMPLE MART REFUND\t499.00 Cr
"""


def entry(db, day, paise, name="Sample Cafe", kind="debit", issuer="ICICI", digits="111", card_type="account",
          body=None, **more):
    raw = None
    if body:
        ms = int((day - datetime(1970, 1, 1)).total_seconds() * 1000)
        raw = RawMessage(idempotency_key=f"{ms}{body}"[:64], source="sms", sender="VM-ICICIT-S", body=body,
                         received_at_ms=ms, received_at_utc=day, device_id="test")
    txn = Transaction(raw_message=raw, source="sms", issuer=issuer, card_last4=digits, card_type=card_type,
                      transaction_type=kind, amount_paise=paise, merchant_clean=name, category="Food & Dining",
                      transacted_at_utc=day, **{"status": "settled", **more})
    db.add(txn)
    db.commit()
    return txn


@pytest.fixture
def ledger(client, db):
    """A bank account and a card that the ledger knows from long before the statements."""
    entry(db, datetime(2026, 10, 1, 6), 100)
    entry(db, datetime(2026, 10, 1, 6), 100, issuer="HDFC", digits="1234", card_type="credit")
    return client


@pytest.fixture
def own(tmp_path, monkeypatch):
    path = tmp_path / "own.json"
    path.write_text(json.dumps({"names": ["SAMPLE OWNER"], "accounts": []}))
    monkeypatch.setenv("OWN_ACCOUNTS_FILE", str(path))
    money_movement.own_accounts.cache_clear()
    yield
    money_movement.own_accounts.cache_clear()


def _bytes(text):
    return text if isinstance(text, bytes) else text.encode()


def look(client, text, account=BANK, name="statement.csv"):
    return client.post("/api/v1/statement/preview", data={"account": account}, files={"file": (name, _bytes(text))})


def rows(client, text, account=BANK):
    res = look(client, text, account)
    assert res.status_code == 200, res.text
    return res.json()["rows"]


def table(*lines):
    return "\n".join(["Date,Narration,Debit,Credit", *lines])


# Rows on the first and last day of a month, so that what lies between must be on this statement
MONTH = ("01/11/2026,FIRST ROW,1.11,", "30/11/2026,LAST ROW,2.22,")


def offered(client, *lines, account=BANK):
    """{(day, bank text): recorded | ticked | asked} for these rows of a whole month's statement."""
    found = rows(client, table(MONTH[0], *lines, MONTH[1]), account)[1:-1]
    assert all(r["note"] for r in found if r["status"] == "new" and not r["ticked"])
    return {(r["date"][-2:], r["bank_text"]): "recorded" if r["status"] == "recorded" else
            "ticked" if r["ticked"] else "asked" for r in found}


def add(client, text, account=BANK, keys=None):
    if keys is None:
        keys = [r["key"] for r in rows(client, text, account) if r["ticked"]]
    return client.post("/api/v1/statement/import", data={"account": account, "rows": json.dumps(keys)},
                       files={"file": ("statement.csv", _bytes(text))})


def undo(client, res):
    return client.post(f"/api/v1/statement/imports/{res.json()['import_id']}/undo")


def imported(db):
    return db.query(Transaction).filter(Transaction.source == "statement").order_by(Transaction.id).all()


# ----- reading -----
def test_separate_columns_below_personal_details(ledger, db):
    before = db.query(Transaction).count()
    res = look(ledger, BANK_FILE)
    page = res.json()
    assert page["counts"] == {"new": 4, "recorded": 0, "left_out": 2, "unreadable": 1}
    assert page["total"] == len(page["rows"]) == sum(page["counts"].values()) == 7
    assert page["other_lines"] == 1
    assert [(r["date"], r["direction"], r["amount_inr"], r["name"]) for r in page["rows"][:3]] == [
        ("2026-11-05", "debit", 1450.5, "Sample Traders"), ("2026-11-06", "credit", 500.0, "Priya Sample"),
        ("2026-11-07", "debit", 63.0, "Sample Cafe")]
    assert "Before 1 Nov 2026" in page["rows"][4]["note"] and "future" in page["rows"][5]["note"]
    assert "12x.00" in page["rows"][6]["note"]
    # Nothing above or below the table comes back, and looking saves nothing
    assert not any(word in res.text for word in ("ASHA", "SAMPLE ROAD", "000001230111", "Legends"))
    assert db.query(Transaction).count() == before and db.query(RawMessage).count() == 0


def test_one_amount_with_a_direction_column(ledger):
    found = rows(ledger, MARKED_FILE)
    assert [(r["date"], r["direction"], r["amount_inr"]) for r in found[:2]] == [
        ("2026-11-05", "debit", 1450.5), ("2026-11-06", "credit", 500.0)]
    # The balance's own Cr says nothing about the amount, so this row is not guessed
    assert found[2]["status"] == "unreadable" and "went out or came in" in found[2]["note"]


def test_card_statement_where_only_credits_are_marked(ledger, db):
    found = rows(ledger, CARD_FILE, CARD)
    assert [(r["direction"], r["amount_inr"]) for r in found] == [
        ("debit", 2499.0), ("credit", 9000.0), ("credit", 499.0)]
    assert add(ledger, CARD_FILE, CARD).json()["added"] == 3
    shop, bill, refund = imported(db)
    assert shop.transacted_at_utc == datetime(2026, 11, 5, 9, 3, 12)  # 14:33:12 in India
    assert bill.transacted_at_utc == datetime(2026, 11, 6, 6, 30)  # no time: midday in India
    assert (bill.category, bill.needs_review) == ("Card Bill Payment", False)
    assert refund.category != "Card Bill Payment"


def test_money_back_on_a_card_is_not_a_bill_payment(ledger, db):
    add(ledger, "Date,Description,Amount\n05/11/2026,REFUND PAYMENT REVERSAL,299.00 Cr\n", CARD)
    assert [(t.category, t.needs_review) for t in imported(db)] == [("Uncategorized", True)]


def test_unmarked_amounts_are_not_guessed(ledger):
    found = rows(ledger, "Date,Description,Amount\n05/11/2026,SAMPLE MART,20.00\n06/11/2026,SAMPLE MART,30.00\n")
    assert [r["status"] for r in found] == ["unreadable", "unreadable"]


def test_a_type_column_only_counts_when_it_says_debit_or_credit(ledger):
    told = rows(ledger, "Date,Description,Type,Amount\n05/11/2026,SHOP A,Debit,20.00\n06/11/2026,SHOP B,Credit,30.00\n")
    assert [r["direction"] for r in told] == ["debit", "credit"]
    other = rows(ledger, "Date,Description,Type,Amount\n05/11/2026,SHOP A,UPI,20.00 Dr\n06/11/2026,SHOP B,POS,30.00 Dr\n")
    assert [r["direction"] for r in other] == ["debit", "debit"]


@pytest.mark.parametrize("written,stored", [
    ("05/11/2026", "2026-11-05"), ("5/11/26", "2026-11-05"), ("05-Nov-26", "2026-11-05"),
    ("5 Nov 2026", "2026-11-05"), ("2026-11-05", "2026-11-05"), ("05.11.2026", "2026-11-05"),
    ("11/25/2026", None), ("31/02/2026", None), ("05/11", None),
])
def test_dates_are_day_first(ledger, written, stored):
    row = rows(ledger, table(f"{written},SHOP,20.00,", "20/11/2026,OTHER,1.00,"))[0]
    assert row["date"] == stored
    assert row["status"] == ("new" if stored else "unreadable")


def test_a_month_first_file_is_not_ticked(ledger):
    found = rows(ledger, table("11/05/2026,SHOP,20.00,", "11/25/2026,SHOP,30.00,"))
    assert found[1]["status"] == "unreadable"
    assert found[0]["status"] == "left_out" or not found[0]["ticked"]
    found = rows(ledger, table("12/11/2026,SHOP,20.00,", "11/25/2026,SHOP,30.00,"))
    assert not found[0]["ticked"] and "month first" in found[0]["note"]


@pytest.mark.parametrize("out,into,why", [
    ("1.005", "", "two decimal"), ("450,00", "", "not a number"), ("NaN", "", "not a number"),
    ("1e5", "", "not a number"), ("-20.00", "", "below zero"), ("20.00", "30.00", "both"),
    ("", "", "no amount"), ("0.00", "0.00", "no amount"), ("99999999999.00", "", "too large"),
    ("20.00 Cr", "", "other way"),
])
def test_amounts_that_cannot_be_trusted(ledger, out, into, why):
    row = rows(ledger, table(f'05/11/2026,SHOP,"{out}","{into}"'))[0]
    assert row["status"] == "unreadable" and why in row["note"] and not row["ticked"]


@pytest.mark.parametrize("line", [
    "05/11/2026,SALARY,,1,234.00,", "05/11/2026,SALARY,,1,234.00,5000.00,", "05/11/2026,RENT,1,234.00,,",
    "05/11/2026,SALARY,,12,34,567.00", "05/11/2026,RENT,Rs. 1,234,,", "05/11/2026,FLAT 12,500,,300.00,",
    "05/11/2026,SALARY,,1,234.00",  # as many cells as the heading, with the rest under Balance
])
def test_an_amount_cut_at_its_comma_is_never_read_as_the_first_part(ledger, line):
    ordinary = "06/11/2026,SHOP,45.00,,900.00"
    found = rows(ledger, "\n".join(["Date,Narration,Debit,Credit,Balance", line, ordinary, ordinary]))
    assert [r["status"] for r in found] == ["unreadable", "new", "new"] and found[0]["amount_inr"] is None


def test_amounts_cut_in_every_row_or_in_the_only_row(ledger):
    heading = "Date,Narration,Debit,Credit,Balance"
    for lines in (["05/11/2026,RENT,1,234.00,,"] * 3, ["05/11/2026,RENT,1,234.00,,"],
                  ["05/11/2026,FLAT 12,500,,300.00,"], ["05/11/2026,FLAT 12,500,,300.00,"] * 2 + ["06/11/2026,SHOP,45.00,,9.00"]):
        found = rows(ledger, "\n".join([heading, *lines]))
        assert {r["status"] for r in found if r["amount_inr"] != 45.0} == {"unreadable"}


def test_whole_rupees_beside_a_small_balance(ledger):
    found = rows(ledger, "Date,Narration,Debit,Credit,Balance\n05/12/2026,TEA,,80,820\n06/12/2026,TEA,20,,800")
    assert [(r["direction"], r["amount_inr"]) for r in found] == [("credit", 80.0), ("debit", 20.0)]


def test_a_quoted_amount_and_one_separator_too_many_in_every_row_are_fine(ledger):
    found = rows(ledger, 'Date,Narration,Debit,Credit,Balance\n05/11/2026,SHOP,"1,234.00",,"567.00",\n'
                         '06/11/2026,SHOP,1,,"2,345.00",\n')
    assert [r["amount_inr"] for r in found] == [1234.0, 1.0]


def test_a_row_with_too_many_columns(ledger):
    row = rows(ledger, table("05/11/2026,BIG BAZAAR,20.00,,EXTRA"))[0]
    assert row["status"] == "unreadable" and "more columns" in row["note"]


@pytest.mark.parametrize("words", ["OPENING BALANCE", "Opening Balance as on 01-11-2026", "B/F", "BALANCE B/F",
                                   "BROUGHT FORWARD", "CLOSING BALANCE", "C/F", "Closing Bal.", "GRAND TOTAL"])
def test_balances_are_not_payments(ledger, words):
    for amounts in (",5000.00", "5000.00,", ","):
        row = rows(ledger, table(f"05/11/2026,{words},{amounts}"))[0]
        assert row["status"] == "left_out" and "balance" in row["note"]
        assert row["name"] == words and row["direction"] is None  # not shown as money received


@pytest.mark.parametrize("shop", ["TOTAL FUEL STATION", "BALANCE YOGA STUDIO", "BF FOODS", "NEW BALANCE SHOES"])
def test_shops_that_only_sound_like_a_balance(ledger, shop):
    assert rows(ledger, table(f"05/11/2026,{shop},50.00,"))[0]["ticked"]


@pytest.mark.parametrize("word,status,ticked", [
    ("SUCCESS", "new", True), ("Completed", "new", True), ("", "new", True), ("NA", "new", True),
    ("Transaction Successful", "new", True), ("05", "new", False), ("FAILED", "left_out", False),
    ("Declined", "left_out", False), ("Payment reversed", "left_out", False), ("Unsuccessful", "left_out", False),
    ("PENDING", "new", False), ("Q7", "new", False),
])
def test_what_the_bank_says_became_of_it(ledger, word, status, ticked):
    row = rows(ledger, f"Date,Narration,Debit,Credit,Status\n05/11/2026,SHOP,50.00,,{word}\n")[0]
    assert (row["status"], row["ticked"]) == (status, ticked) and (ticked or word in row["note"])


def test_left_out_rows_say_why_and_decide_nothing_for_others(ledger):
    found = rows(ledger, "Date,Narration,Amount,Dr/Cr,Status\n01/11/2026,OPENING BALANCE,5000.00,Cr,SUCCESS\n"
                         "02/11/2026,SHOP,50.00,Cr,FAILED\n03/11/2026,SHOP,60.00,,SUCCESS\n")
    assert "balance" in found[0]["note"] and "FAILED" in found[1]["note"] and found[1]["amount_inr"] == 50.0
    # Neither shows that this file marks only the credits, so the last row has no direction
    assert found[2]["status"] == "unreadable"


def test_a_second_heading_is_followed(ledger):
    text = ("Date,Narration,Withdrawal,Deposit,Balance\n05/11/2026,SHOP,100.00,,900.00\n"
            "Date,Narration,Deposit,Withdrawal,Balance\n06/11/2026,REFUND,55.00,,955.00\n"
            "Date,Narration,Withdrawal,Deposit,Balance\n07/11/2026,CAFE,20.00,,935.00\n")
    page = look(ledger, text).json()
    assert [(r["direction"], r["amount_inr"]) for r in page["rows"]] == [
        ("debit", 100.0), ("credit", 55.0), ("debit", 20.0)]
    assert page["other_lines"] == 2


def test_rows_under_a_heading_in_other_words_are_not_guessed(ledger):
    text = ("Date,Narration,Withdrawal,Deposit\n05/11/2026,SHOP,100.00,\n"
            "Date,What it was,Came in,Went out\n06/11/2026,REFUND,55.00,\n")
    found = rows(ledger, text)
    assert [r["status"] for r in found] == ["new", "unreadable"] and "heading changes" in found[1]["note"]


def test_credits_marked_in_one_table_say_nothing_about_another(ledger):
    text = ("Date,Narration,Amount,Dr/Cr\n05/11/2026,REFUND,100.00,Cr\n05/11/2026,SHOP,10.00,\n"
            "Date,Narration,Currency,Amount,Dr/Cr\n06/11/2026,SHOP,USD,55.00,\n")
    assert [r["direction"] for r in rows(ledger, text)] == ["credit", "debit", None]


def test_a_row_without_a_name_shows_the_banks_words(ledger):
    row = rows(ledger, table("05/11/2026,UPI/9999999999@ybl/600000000001,25000.00,"))[0]
    assert row["name"] == "UPI/9999999999@ybl/600000000001"


def test_exact_paise(ledger, db):
    assert add(ledger, table('05/11/2026,SHOP,"₹1,00,000.29",', "05/11/2026,SHOP,Rs. 0.07,")).json()["added"] == 2
    assert [t.amount_paise for t in imported(db)] == [10000029, 7]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252", "utf-16"])
def test_encodings(ledger, encoding):
    text = table("05/11/2026,CAFÉ SAMPLE,20.00,").replace("\n", "\r\n")
    assert rows(ledger, text.encode(encoding))[0]["bank_text"] == "CAFÉ SAMPLE"


@pytest.mark.parametrize("data,words", [
    (b"%PDF-1.7 ...", "PDF"), (b"PK\x03\x04....", "Excel"), (b"\xd0\xcf\x11\xe0....", "Excel"),
    (b"OFXHEADER:100\n", "OFX"), (b"<html><table>", "web page"), (b"", "empty"), (b" \n ", "empty"),
    (b"ab\x00\x01\x02cd", "not a text file"), (b"hello there\nno table here", "find the table"),
    (b"Date,Narration,Debit,Credit\n", "no payments"), (b"\xff\xfe\x00", "find the table"),
    (b'Date,Narration,Debit,Credit\n05/11/2026,"SHOP,20.00,\n06/11/2026,SHOP,30.00,\n', "quotation mark"),
    (b"Date,Narration,Debit,Credit\n" + b"05/11/2026,S,1.00,\n" * 5001, "5,000 rows"),
    (b"x" * (2 * 1024 * 1024 + 1), "2 MB"), (b"a" * 200000 + b",\n", "find the table"),
])
def test_unsuitable_files_get_a_plain_message(ledger, db, data, words):
    before = db.query(Transaction).count()
    for res in (look(ledger, data), add(ledger, data, keys=["stmt_x"])):
        assert res.status_code == 422
        assert isinstance(res.json()["detail"], str) and words in res.json()["detail"]
    assert db.query(Transaction).count() == before


def test_account_must_be_one_the_ledger_knows(ledger, db):
    entry(db, datetime(2026, 11, 5, 8), 6300, issuer="VM-SAMPLE-S", digits=None, card_type="debit",
          parsed_by_template_id="manual_conversion")
    entry(db, datetime(2026, 11, 5, 8), 6300, issuer="Google Pay", digits=None, card_type="upi")
    known = ledger.get("/api/v1/statement/accounts").json()
    assert known == [{"value": CARD, "label": "HDFC ··1234 (credit card)"},
                     {"value": BANK, "label": "ICICI ··111 (bank account)"}]
    for account in ("", "Nobody|999"):
        res = look(ledger, BANK_FILE, account)
        assert res.status_code == 422 and "Choose the account" in res.json()["detail"]


def test_the_sender_of_an_unknown_message_is_not_an_account(ledger, db):
    guess = dict(day=datetime(2026, 10, 2, 6), paise=100, parsed_by_template_id="generic_fallback")
    entry(db, issuer="GPAY", digits="111", **guess)
    entry(db, issuer="ICICIT", digits=None, card_type="debit", **guess)
    for issuer in ("SBI", "SBI", "SBIUPI"):  # one account, known only from such messages
        entry(db, issuer=issuer, digits="4321", card_type="account" if issuer == "SBI" else "credit", **guess)
    assert [a["label"] for a in ledger.get("/api/v1/statement/accounts").json()] == [
        "HDFC ··1234 (credit card)", "ICICI ··111 (bank account)", "SBI ··4321 (bank account)"]


# ----- comparing -----
@pytest.mark.parametrize("issuer, digits, card_type, expected", [
    ("GPAY", "111", "account", "asked"), ("ICICIT", None, "debit", "asked"), ("GPAY", "4321", "account", "ticked")])
def test_an_entry_under_the_senders_name_is_asked_about(ledger, db, issuer, digits, card_type, expected):
    entry(db, datetime(2026, 11, 15, 8), 6300, issuer=issuer, digits=digits, card_type=card_type,
          parsed_by_template_id="generic_fallback")
    assert offered(ledger, "15/11/2026,SAMPLE CAFE,63.00,") == {("15", "SAMPLE CAFE"): expected}


def test_one_entry_answers_for_one_row(ledger, db):
    entry(db, datetime(2026, 11, 7, 8), 6300)
    found = [r for r in rows(ledger, BANK_FILE) if r["amount_inr"] == 63.0]
    assert sorted(r["status"] for r in found) == ["new", "recorded"]


def test_posted_late_but_not_too_late(ledger, db):
    entry(db, datetime(2026, 11, 15, 8), 6300)
    status = {day: list(offered(ledger, f"{day}/11/2026,SAMPLE CAFE,63.00,").values())[0]
              for day in ("12", "13", "15", "20", "21")}
    assert status == {"12": "ticked", "13": "recorded", "15": "recorded", "20": "recorded", "21": "ticked"}


@pytest.mark.parametrize("days", [range(4, 11), (4, 7), (4, 5, 9, 14)])
def test_a_shop_that_posts_late_every_time(ledger, db, days):
    """Each row's closest entry belongs to the row before it, so they must be paired as a group."""
    late = 1 if len(days) == 7 else 3
    for day in days:
        entry(db, datetime(2026, 11, day, 8), 4000, name="Metro Rail", issuer="HDFC", digits="1234", card_type="credit")
    found = offered(ledger, *(f"{day + late:02}/11/2026,METRO RAIL,40.00," for day in days), account=CARD)
    assert list(found.values()) == ["recorded"] * len(days)


def test_one_payment_too_many_is_asked_about(ledger, db):
    for day in (4, 6):
        entry(db, datetime(2026, 11, day, 8), 4000, name="Metro Rail")
    found = offered(ledger, *(f"{day:02}/11/2026,METRO RAIL,40.00," for day in (4, 5, 6)))
    # The rows on the entries' own days are theirs; the one between is the question
    assert found == {("04", "METRO RAIL"): "recorded", ("05", "METRO RAIL"): "asked", ("06", "METRO RAIL"): "recorded"}


def test_different_reference_numbers_are_never_one_payment(ledger, db):
    sms(db, "ICICI Bank Acct XX111 debited for Rs 70.00 on 15-Nov-26; BOOK CORNER credited. UPI:600000000001.",
        datetime(2026, 11, 15, 8))
    assert offered(ledger, "15/11/2026,UPI/600000000002/BOOK CORNER/b@ybl,70.00,") == {
        ("15", "UPI/600000000002/BOOK CORNER/b@ybl"): "asked"}
    # The number settles whose entry it is, so an equal payment beside it is surely another one
    assert list(offered(ledger, "15/11/2026,UPI/600000000001/BOOK CORNER/b@ybl,70.00,",
                        "16/11/2026,BOOK CORNER,70.00,").values()) == ["recorded", "ticked"]


def test_the_reason_names_the_likeliest_entry(ledger, db):
    entry(db, datetime(2026, 10, 31, 8), 6300, name="Sample Cafe")
    entry(db, datetime(2026, 11, 3, 8), 6300, name="Other Books")
    row = rows(ledger, table(MONTH[0], "03/11/2026,SAMPLE CAFE,63.00,", MONTH[1]))[1]
    assert row["note"].startswith("Could be Sample Cafe on 31 Oct (ICICI), which is already recorded.")


def test_initials_alone_do_not_make_two_shops_one(ledger, db):
    entry(db, datetime(2026, 11, 15, 8), 6300, name="S K Books")
    assert list(offered(ledger, "15/11/2026,S K FLOWERS,63.00,").values()) == ["asked"]


@pytest.mark.parametrize("day", ["15", "16"])
def test_another_shop_is_never_called_recorded(ledger, db, day):
    entry(db, datetime(2026, 11, 15, 8), 10000, name="Metro Rail")
    assert offered(ledger, f"{day}/11/2026,BLUE BOOKS,100.00,") == {(day, "BLUE BOOKS"): "asked"}
    # Even beside the row that may be the Metro's own, under a name nobody would recognise
    both = offered(ledger, "15/11/2026,BLUE BOOKS,100.00,", "16/11/2026,DMRC LTD,100.00,")
    assert set(both.values()) == {"asked"}


@pytest.mark.parametrize("made,posted,answer", [
    (31, "02/11", "asked"),  # made the day before the file starts: it may be on the last statement
    (3, "05/11", "recorded"), (28, "30/11", "asked"),  # posted after the file ends: maybe on the next one
    (30, "30/11", "asked"),  # "cash wdl" is in both names, but so it is for any other cash withdrawal
])
def test_an_entry_near_the_edge_may_be_on_another_statement(ledger, db, made, posted, answer):
    entry(db, datetime(2026, 10 if made == 31 else 11, made, 8), 200000, name="ATM Cash Wdl")
    found = offered(ledger, f"{posted}/2026,NFS/CASH WDL/9999,2000.00,")
    assert list(found.values()) == [answer]


@pytest.mark.parametrize("made,posted,answer", [
    ("31/10", "02", "recorded"), ("30/10", "02", "asked"), ("28/11", "30", "recorded"), ("27/11", "30", "asked")])
def test_the_same_shop_a_day_or_two_later_is_not_worth_a_question(ledger, db, made, posted, answer):
    made = datetime.strptime(f"{made}/2026", "%d/%m/%Y").replace(hour=8)
    entry(db, made, 6300)
    assert list(offered(ledger, f"{posted}/11/2026,SAMPLE CAFE KOCHI,63.00,").values()) == [answer]
    entry(db, made, 6300)  # with two of them, one may be on the other statement
    assert list(offered(ledger, f"{posted}/11/2026,SAMPLE CAFE KOCHI,63.00,").values()) == ["asked"]


@pytest.mark.parametrize("order", [("HOTEL SARAVANA", "HOTEL ARYAAS"), ("HOTEL ARYAAS", "HOTEL SARAVANA")])
def test_the_full_name_beats_a_shared_word(ledger, db, order):
    entry(db, datetime(2026, 11, 10, 8), 30000, name="Hotel Aryaas")
    found = offered(ledger, *(f"10/11/2026,{name},300.00," for name in order))
    assert found == {("10", "HOTEL ARYAAS"): "recorded", ("10", "HOTEL SARAVANA"): "asked"}


def test_a_shared_word_is_a_question_when_two_rows_have_it_or_the_file_may_end_too_soon(ledger, db):
    entry(db, datetime(2026, 11, 10, 8), 30000, name="Hotel Aryaas Kochi")
    assert list(offered(ledger, "10/11/2026,HOTEL SARAVANA,300.00,").values()) == ["recorded"]
    assert list(offered(ledger, "10/11/2026,HOTEL SARAVANA,300.00,", "10/11/2026,KOCHI SWEETS,300.00,").values()) == ["asked"] * 2
    entry(db, datetime(2026, 11, 30, 8), 40000, name="Hotel Aryaas")
    assert list(offered(ledger, "30/11/2026,HOTEL SARAVANA,400.00,").values()) == ["asked"]


def test_a_row_dated_in_the_future_does_not_stretch_the_period(ledger, db):
    entry(db, datetime(2026, 11, 27, 8), 6300)
    found = rows(ledger, table("01/11/2026,FIRST ROW,1.11,", "30/11/2026,SAMPLE CAFE,63.00,", "30/11/2099,TYPO,1.00,"))
    assert found[1]["status"] == "new" and not found[1]["ticked"]


def test_digits_of_a_card_and_of_an_account_are_not_the_same(ledger, db):
    entry(db, datetime(2026, 11, 15, 8), 6300, digits="9111", card_type="credit")
    assert offered(ledger, "15/11/2026,SAMPLE CAFE,63.00,") == {("15", "SAMPLE CAFE"): "ticked"}


def test_direction_and_account_must_agree(ledger, db):
    entry(db, datetime(2026, 11, 5, 8), 6300, kind="credit")
    entry(db, datetime(2026, 11, 5, 8), 6300, issuer="HDFC", digits="1234", card_type="credit")
    row = rows(ledger, table("05/11/2026,SAMPLE CAFE,63.00,"))[0]
    assert row["status"] == "new" and row["ticked"]


def test_split_bill_matches_on_the_full_amount(ledger, db):
    txn = entry(db, datetime(2026, 11, 5, 8), 6300)
    people.split_bill(db, txn, 2100, [(None, "Priya Sample", 4200)])
    db.commit()
    assert rows(ledger, table("05/11/2026,SAMPLE CAFE,63.00,"))[0]["status"] == "recorded"
    assert rows(ledger, table("05/11/2026,SAMPLE CAFE,21.00,"))[0]["status"] == "new"


def test_a_removed_entry_is_not_brought_back(ledger, db):
    entry(db, datetime(2026, 11, 5, 8), 6300, status="ignored")
    row = rows(ledger, table("05/11/2026,SAMPLE CAFE,63.00,"))[0]
    assert row["status"] == "recorded" and "You removed this one" in row["note"]


def test_what_a_friend_paid_is_not_on_my_statement(ledger, db):
    entry(db, datetime(2026, 11, 5, 8), 6300, issuer="Priya Sample", digits=None, card_type="friend")
    assert rows(ledger, table("05/11/2026,SAMPLE CAFE,63.00,"))[0]["ticked"]


def test_a_name_beats_a_date(ledger, db):
    entry(db, datetime(2026, 11, 15, 8), 6300, name="Other Books")
    near = entry(db, datetime(2026, 11, 14, 8), 6300, name="Sample Cafe")
    found = rows(ledger, table(MONTH[0], "15/11/2026,SAMPLE CAFE,63.00,", "15/11/2026,OTHER BOOKS,63.00,", MONTH[1]))
    assert found[1]["note"] == f"{near.merchant_clean}, 14 Nov" and found[2]["note"] == "Other Books, 15 Nov"


def test_a_shared_reference_number_settles_it(ledger, db):
    body = "ICICI Bank Acct XX111 debited for Rs 63.00 on 05-Nov-26; X credited. UPI:600000000077."
    entry(db, datetime(2026, 11, 5, 8), 6300, name="Something Else", body=body)
    same = rows(ledger, table("06/11/2026,UPI/600000000077/SAMPLE CAFE/a@ybl,63.00,"))[0]
    other = rows(ledger, table("06/11/2026,UPI/600000000078/SAMPLE CAFE/a@ybl,63.00,"))[0]
    assert same["status"] == "recorded"
    assert other["status"] == "new" and not other["ticked"]


@pytest.mark.parametrize("words", ["NEFT DR-ICIC0001111-PRIYA SAMPLE-123401234567", "ACH D-UPI 600000000099-GYM"])
def test_a_number_that_comes_back_every_month_settles_nothing(ledger, db, words):
    """The payee's account number, or the mandate's."""
    add(ledger, table("01/11/2026,FIRST ROW,1.11,", f"28/11/2026,{words},12000.00,"))
    assert len(imported(db)) == 2
    found = rows(ledger, table("01/12/2026,FIRST ROW,1.11,", f"28/12/2026,{words},12000.00,"))
    assert found[1]["status"] == "new" and found[1]["ticked"]


@pytest.mark.parametrize("words,days", [
    ("SAMPLE CAFE KOCHI", ["30/11", "01/12"]), ("NFS/CASH WDL/9999", ["30/11", "02/12"]),
    ("ACH D-UPI 600000000099-GYM", ["30/11", "01/12", "02/12", "03/12"]),
    ("IMPS-{ref}-PRIYA SAMPLE-123401234567", ["28/11", "03/12"]), ("IMPS-{ref}-PRIYA SAMPLE-123401234567", ["30/11", "30/11"])])
def test_next_months_file_loses_nothing_to_the_last_import(ledger, db, words, days):
    lines = [f"{day}/2026,{words.format(ref=600000000101 + i)},40.00," for i, day in enumerate(days)]
    add(ledger, table(lines[0]))
    assert len(imported(db)) == 1
    found = rows(ledger, table(*lines[1:]))
    assert all(r["status"] == "new" and not r["ticked"] and "already recorded" in r["note"] for r in found)
    # The same row in a later file that overlaps is still known
    assert rows(ledger, table(*lines))[0]["status"] == "recorded"


def test_a_number_used_every_day_goes_to_the_closest_day(ledger, db):
    for day in (10, 12):
        entry(db, datetime(2026, 11, day, 8), 5000, name=None, body=f"Rs 50.00 debited. UPI:600000000055. {day}")
    found = offered(ledger, *(f"{day}/11/2026,UPI/600000000055/PASS {day},50.00," for day in (11, 12, 10)))
    assert {day: status for (day, _), status in found.items()} == {"10": "recorded", "11": "ticked", "12": "recorded"}


def test_unsure_is_left_for_the_user(ledger, db):
    entry(db, datetime(2026, 11, 2, 8), 6300, name="Other Shop")
    page = look(ledger, table("05/11/2026,SAMPLE CAFE,63.00,")).json()
    row = page["rows"][0]
    assert (row["status"], row["ticked"], page["unsure"]) == ("new", False, 1)
    assert "Other Shop on 2 Nov" in row["note"]
    # The user knows better: ticking adds it
    assert add(ledger, table("05/11/2026,SAMPLE CAFE,63.00,"), keys=[row["key"]]).json()["added"] == 1


def test_a_word_like_store_does_not_make_two_shops_one(ledger, db):
    entry(db, datetime(2026, 11, 2, 8), 6300, name="Other Store")
    row = rows(ledger, table("05/11/2026,SAMPLE STORE PVT LTD,63.00,"))[0]
    assert row["status"] == "new" and not row["ticked"]


def test_a_upi_app_alert_without_digits_is_a_doubt(ledger, db):
    entry(db, datetime(2026, 11, 5, 8), 6300, issuer="Google Pay", digits=None, card_type="upi")
    row = rows(ledger, table("05/11/2026,SAMPLE CAFE,63.00,"))[0]
    assert row["status"] == "new" and not row["ticked"] and "Google Pay" in row["note"]


# ----- adding -----
def test_adding_twice_adds_once(ledger, db):
    keys = [r["key"] for r in rows(ledger, BANK_FILE) if r["ticked"]]
    before = db.query(Transaction).count()
    first, second = add(ledger, BANK_FILE, keys=keys), add(ledger, BANK_FILE, keys=keys)
    assert (first.json()["added"], second.json()["added"]) == (4, 0)
    assert db.query(Transaction).count() == before + 4
    assert look(ledger, BANK_FILE).json()["counts"] == {"new": 0, "recorded": 4, "left_out": 2, "unreadable": 1}


def test_only_ticked_rows_are_added_and_amounts_come_from_the_file(ledger, db):
    key = rows(ledger, BANK_FILE)[0]["key"]
    assert add(ledger, BANK_FILE, keys=[key]).json()["added"] == 1
    assert [t.amount_paise for t in imported(db)] == [145050]
    changed = add(ledger, BANK_FILE.replace("500.00", "900.00"), keys=[rows(ledger, BANK_FILE)[1]["key"]])
    assert changed.status_code == 422 and "changed" in changed.json()["detail"]


@pytest.mark.parametrize("sent", ["", "{}", "[1]", "nonsense", "[]"])
def test_a_bad_list_of_rows_adds_nothing(ledger, db, sent):
    res = ledger.post("/api/v1/statement/import", data={"account": BANK, "rows": sent},
                      files={"file": ("a.csv", BANK_FILE.encode())})
    assert res.status_code == 422 and isinstance(res.json()["detail"], str)
    assert imported(db) == []


def test_import_leaves_the_rest_of_the_ledger_alone(ledger, db):
    body = "ICICI Bank Acct XX111 debited for Rs 75.00 on 10-Nov-26; SOMEONE credited. UPI:600000000023."
    old = entry(db, datetime(2026, 11, 10, 8), 7500, name="Edited", body=body)
    stamp = old.updated_at_utc
    assert add(ledger, table("05/11/2026,SAMPLE,450.00,")).json()["added"] == 1
    db.refresh(old)
    assert (old.merchant_clean, old.updated_at_utc) == ("Edited", stamp)
    assert ledger.post("/api/v1/parser/upload-statement").status_code in (404, 405)  # the old way in is gone


def test_new_entries_are_sorted_like_a_bank_message(ledger, db, own):
    db.add(Tag(name="Sample Trip", start_date=datetime(2026, 11, 5), end_date=datetime(2026, 11, 5, 23, 59, 59),
               auto_tag_active=True))
    db.commit()
    text = table(
        "05/11/2026,UPI/600000000001/PRIYA SAMPLE/p@ybl/BANK,20.00,",
        "06/11/2026,UPI/CRED/cred.club@axisb/payment on/BANK/600000000002,9000.00,",
        "06/11/2026,IMPS/600000000003/SAMPLE OWNER/BANK,5000.00,",
        "06/11/2026,NFS/CASH WDL/600000000004,2000.00,",
        "06/11/2026,NEFT CR-X-SAMPLE OWNER,,7000.00",
        "06/11/2026,NEFT CR-X-SAMPLE COMPANY-SAMPLE OWNER,,8000.00")
    res = add(ledger, text).json()
    friend, bill, to_self, cash, from_self, salary = imported(db)
    assert friend.needs_review and [t.name for t in friend.tags] == ["Sample Trip"]
    assert db.query(Person).filter(Person.name == "Priya Sample", Person.guessed.is_(True)).count() == 1
    assert [t.category for t in (bill, to_self, cash, from_self)] == [
        "Card Bill Payment", "Self Transfer", "Cash Withdrawal", "Self Transfer"]
    # The holder's own name printed beside the payer's must not hide income
    assert (salary.category, salary.needs_review) == ("Uncategorized", True)
    assert res["needs_review"] == sum(t.needs_review for t in imported(db))
    totals = ledger.get("/api/v1/transactions/totals", params={"from": "2026-11-01"}).json()
    assert (totals["spent_inr"], totals["received_inr"]) == (20.0, 8000.0)


def test_imported_rows_are_never_read_as_messages(ledger, db):
    text = table("05/11/2026,ICICI Bank Acct XX111 debited for Rs 99.00 on 05-Nov-26; SHOP credited,20.00,")
    add(ledger, text)
    txn = imported(db)[0]
    before = (txn.amount_paise, txn.merchant_clean, txn.category, txn.updated_at_utc)
    reparse_all(db)
    db.refresh(txn)
    assert (txn.amount_paise, txn.merchant_clean, txn.category, txn.updated_at_utc) == before
    assert len(imported(db)) == 1
    # Nor do they crowd out the messages that need attention
    assert all(m["sender"] != "STATEMENT" for m in ledger.get("/api/v1/ingest/raw-messages").json())


def sms(db, body, when, sender="VM-ICICIT-S", source="sms"):
    ms = int((when - datetime(1970, 1, 1)).total_seconds() * 1000)
    raw = RawMessage(idempotency_key=f"{ms}{len(body)}", source=source, sender=sender, body=body,
                     received_at_ms=ms, received_at_utc=when, device_id="test")
    db.add(raw)
    db.commit()
    return reparse_raw_message(db, raw)


def test_a_late_sms_joins_the_imported_entry(ledger, db):
    add(ledger, table("05/11/2026,UPI/600000000001/SAMPLE CAFE/a@ybl,63.00,", "05/11/2026,SAMPLE STORE,80.00,",
                      "05/11/2026,SAMPLE STORE,90.00,"))
    cafe, store, last = imported(db)
    message = "ICICI Bank Acct XX111 debited for Rs {} on {}; {} credited.{}"
    when = datetime(2026, 11, 5, 9)
    assert sms(db, message.format("63.00", "05-Nov-26", "OTHER NAME", " UPI:600000000001."), when).id == cafe.id
    assert sms(db, message.format("80.00", "05-Nov-26", "SAMPLE STORE", ""), when).id == store.id
    # A second equal payment, another shop, or the next day's payment is a payment of its own
    assert sms(db, message.format("80.00", "05-Nov-26", "SAMPLE STORE", ""), when + timedelta(hours=2)).id != store.id
    assert sms(db, message.format("90.00", "05-Nov-26", "ANOTHER PLACE", ""), when).id != last.id
    assert sms(db, message.format("90.00", "06-Nov-26", "SAMPLE STORE", ""), when + timedelta(days=1)).id != last.id


def alert(db, body, when):
    return sms(db, body, when, "com.google.android.apps.nbu.paisa.user", "notification")


def test_a_late_alert_from_a_upi_app_joins_the_imported_entry(ledger, db):
    add(ledger, table("05/11/2026,UPI/600000000001/BOOK CORNER/b@ybl,70.00,", "05/11/2026,FLOWER POINT,80.00,"))
    book, flower = imported(db)
    noon = datetime(2026, 11, 5, 7)
    assert alert(db, "Paid ₹70 to Book Corner", noon).id == book.id
    # The bank's own message about it still finds the same entry, by its number
    assert sms(db, "ICICI Bank Acct XX111 debited for Rs 70.00 on 05-Nov-26; BOOK CORNER credited. UPI:600000000001.",
               noon + timedelta(hours=9)).id == book.id
    # One entry answers for one alert, and a payment that wasn't made by UPI for none
    assert alert(db, "Paid ₹70 to Book Corner", noon + timedelta(hours=3)).id != book.id
    assert alert(db, "Paid ₹80 to Flower Point", noon).id != flower.id


@pytest.mark.parametrize("text,days", [("Paid ₹70 to Book Corner", 1), ("Paid ₹70 to Book Corner", -1),
                                       ("Paid ₹70 to Flower Corner", 0), ("Paid ₹71 to Book Corner", 0)])
def test_an_alert_about_another_payment_stays_apart(ledger, db, text, days):
    add(ledger, table("05/11/2026,UPI/600000000001/BOOK STORE/b@ybl,70.00,"))
    assert alert(db, text.replace("Corner", "Store"), datetime(2026, 11, 5, 7) + timedelta(days=days)).id != imported(db)[0].id


def test_a_payment_made_after_the_import_is_its_own(ledger, db):
    later = datetime.utcnow() + timedelta(hours=1)
    today = datetime.utcnow() + timedelta(hours=5, minutes=30)
    assert add(ledger, table(f"{today:%d/%m/%Y},SAMPLE CAFE,63.00,")).json()["added"] == 1
    body = f"ICICI Bank Acct XX111 debited for Rs 63.00 on {later + timedelta(hours=5, minutes=30):%d-%b-%y}; SAMPLE CAFE credited."
    assert sms(db, body, later).id != imported(db)[0].id


# ----- taking it back -----
def test_undo_removes_only_that_import(ledger, db):
    before = {t.id for t in db.query(Transaction)}
    first = add(ledger, table("05/11/2026,SAMPLE CAFE,63.00,"))
    second = add(ledger, table("06/11/2026,UPI/600000000001/PRIYA SAMPLE/p@ybl,20.00,"))
    assert undo(ledger, second).json() == {"removed": 1, "kept": []}
    assert [t.amount_paise for t in imported(db)] == [6300]
    assert [p.name for p in db.query(Person)] == ["Sample Cafe"] and db.query(RawMessage).count() == 1
    again = undo(ledger, second)
    assert again.status_code == 422 and "already been undone" in again.json()["detail"]
    assert undo(ledger, first).json()["removed"] == 1
    assert {t.id for t in db.query(Transaction)} == before
    # What was undone can be added again
    assert add(ledger, table("05/11/2026,SAMPLE CAFE,63.00,")).json()["added"] == 1


def test_an_old_undo_cannot_remove_a_later_import(ledger, db):
    first = add(ledger, table("05/11/2026,SAMPLE CAFE,63.00,"))
    undo(ledger, first)
    second = add(ledger, table("06/11/2026,SAMPLE STORE,80.00,"))
    assert second.json()["import_id"] != first.json()["import_id"]
    assert undo(ledger, first).status_code == 422
    assert [t.amount_paise for t in imported(db)] == [8000]


def test_a_failure_after_saving_does_not_deny_what_was_saved(ledger, db, monkeypatch):
    def broken(*args):
        raise RuntimeError("made up")
    monkeypatch.setattr("app.services.statement.apply_pots", broken)
    res = add(ledger, table("05/11/2026,SAMPLE CAFE,63.00,"))
    assert res.status_code == 200 and (res.json()["added"], res.json()["finished"]) == (1, False)
    assert len(imported(db)) == 1
    assert undo(ledger, res).json()["removed"] == 1


def test_undo_keeps_an_entry_whose_trip_was_taken_off(ledger, db):
    db.add(Tag(name="Sample Trip", start_date=datetime(2026, 11, 5), end_date=datetime(2026, 11, 5, 23, 59, 59),
               auto_tag_active=True))
    db.commit()
    res = add(ledger, table("05/11/2026,SAMPLE CAFE,63.00,"))
    txn = imported(db)[0]
    assert ledger.delete(f"/api/v1/transactions/{txn.id}/tags/Sample Trip").status_code == 200
    again = undo(ledger, res)
    assert again.status_code == 422 and "edited" in again.json()["detail"]


def _split(client, db, txn):
    assert client.post(f"/api/v1/transactions/{txn.id}/split", json={"my_share_inr": 10}).status_code == 200


def _share(client, db, txn):
    res = client.post(f"/api/v1/splits/{txn.id}", json={
        "my_share_inr": 21, "people": [{"name": "Priya Sample", "amount_inr": 42}]})
    assert res.status_code == 200, res.text


def _note(client, db, txn):
    assert client.put(f"/api/v1/transactions/{txn.id}/notes", json={"notes": "team lunch"}).status_code == 200


def _tag(client, db, txn):
    assert client.post(f"/api/v1/transactions/{txn.id}/tags", json={"tag_name": "Work"}).status_code == 200


def _categorise(client, db, txn):
    assert client.post(f"/api/v1/categories/{txn.id}/categorize", json={"category": "Grocery"}).status_code == 200


def _dismiss(client, db, txn):
    txn.status, txn.review_source = "ignored", "user_dismissed"
    db.commit()


def _late_sms(client, db, txn):
    sms(db, "ICICI Bank Acct XX111 debited for Rs 63.00 on 05-Nov-26; SAMPLE CAFE credited.", datetime(2026, 11, 5, 9))


@pytest.mark.parametrize("work,reason", [
    (_split, "split"), (_share, "split"), (_note, "edited"), (_tag, "edited"), (_categorise, "edited"),
    (_dismiss, "removed it yourself"), (_late_sms, "bank message"),
])
def test_undo_keeps_what_the_user_has_worked_on(ledger, db, work, reason):
    res = add(ledger, table("05/11/2026,SAMPLE CAFE,63.00,", "06/11/2026,SAMPLE STORE,80.00,"))
    cafe = imported(db)[0]
    work(ledger, db, cafe)
    done = undo(ledger, res).json()
    assert done["removed"] == 1 and [k["name"] for k in done["kept"]] == ["Sample Cafe"]
    assert reason in done["kept"][0]["reason"]
    assert [t.id for t in imported(db)] == [cafe.id]
    # Now only that one is left, and Undo says so instead of doing nothing quietly
    again = undo(ledger, res)
    assert again.status_code == 422 and reason in again.json()["detail"]


def test_undo_puts_back_the_other_half_of_an_own_transfer(ledger, db):
    body = "Your A/c No xxxx9999 has been credited by Rs. 1,500.00 on 05-NOV-2026. UPI:600000000055"
    other = entry(db, datetime(2026, 11, 5, 8), 150000, name=None, kind="credit", issuer="Other Bank",
                  digits="9999", body=body, needs_review=True)
    res = add(ledger, table("05/11/2026,UPI/600000000055/a@ybl,1500.00,"))
    db.refresh(other)
    assert (other.category, other.needs_review) == ("Self Transfer", False)
    undo(ledger, res)
    db.refresh(other)
    assert (other.category, other.needs_review) == ("Food & Dining", True)


def test_only_one_undo_or_import_runs_at_a_time(db, monkeypatch):
    monkeypatch.setattr(svc, "_undo", lambda db, import_id: svc._one_import_at_a_time.locked())
    assert svc.undo(db, 1) is True and not svc._one_import_at_a_time.locked()


def test_undo_with_a_shared_account(ledger, db, own):
    entry(db, datetime(2026, 10, 2, 6), 100, issuer="Pool", digits="7777")
    spent = entry(db, datetime(2026, 11, 4, 8), 300000, name=None)
    spent.category, spent.needs_review = "Uncategorized", True
    db.commit()
    made = ledger.post("/api/v1/pot-accounts", json={"issuer": "Pool", "card_last4": "7777", "category": "Rent"})
    res = add(ledger, table("05/11/2026,NEFT-X-SAMPLE OWNER,,3000.00"), "Pool|7777")
    db.refresh(spent)
    assert made.status_code in (200, 201), made.text
    assert spent.category == "Rent"
    assert undo(ledger, res).json()["removed"] == 1
    db.refresh(spent)
    assert (spent.category, spent.needs_review) == ("Uncategorized", True)
