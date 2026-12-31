"""Layouts copied from the three apps, with made-up names."""
from datetime import datetime

from app.models.transaction import Transaction
from app.services import screenshot


def line(text, left, top, width=300, height=40):
    return {"text": text, "left": left, "top": top, "right": left + width, "bottom": top + height}


def column(*texts, left=200):
    return [line(t, left, 200 + i * 75) for i, t in enumerate(texts)]


def test_splitwise_where_a_friend_paid(db):
    draft = screenshot.read(db, column(
        "Sample Diner", "₹900.00", "Sample Group", "Added by sam on 28 Dec 2026", "sam paid ₹900.00",
        "You owe ₹300.00", "sam owes ₹300.00", "Test A. owes ₹300.00"))
    assert (draft["app"], draft["title"], draft["total_inr"], draft["day"]) == ("Splitwise", "Sample Diner", 900, "2026-12-28")
    assert draft["payer_is_me"] is False and draft["payer"]["name"] == "sam" and draft["my_share_inr"] == 300
    assert draft["warnings"] == []


def _gpay_row(y, name, status, amount):
    return [line(name, 245, y), line(status, 245, y + 55, 200), line(amount, 770, y + 28, 140)]


def test_gpay_request_finds_the_payment(db):
    bill = Transaction(source="sms", issuer="HDFC", card_type="account", transaction_type="debit", amount_paise=90000,
                       merchant_clean="Sample Mandi", category="Food & Dining", transacted_at_utc=datetime.utcnow())
    db.add(bill)
    db.commit()
    lines = [line("Sample", 400, 50), line("Total: ₹900", 340, 350), line("₹600 paid", 145, 525, 200),
             line("2 of 3 paid", 65, 745, 200),
             *_gpay_row(880, "Test Asha", "Unpaid", "₹300.00"),
             *_gpay_row(1075, "Test Ravi", "Paid", "₹300.00"),
             *_gpay_row(1270, "You", "Sent this request", "₹300.00")]
    draft = screenshot.read(db, lines)
    assert draft["payer_is_me"] is True and draft["match"]["txn_id"] == bill.id
    assert [(p["name"], p["amount_inr"], p["paid"]) for p in draft["people"]] == [
        ("Test Asha", 300, False), ("Test Ravi", 300, True), ("You", 300, True)]
    assert draft["my_share_inr"] == 300 and draft["warnings"] == []


def test_split_table_takes_the_last_column_and_asks_who_paid(db):
    lines = [line("Participant", 40, 100, 150), line("Expense", 650, 100, 120), line("Split share", 1140, 100, 170)]
    for i, name in enumerate(["Test Asha", "Test Ravi"]):
        y = 250 + i * 105
        lines += [line(name, 90, y, 200), line("₹200", 650, y, 120), line("₹210.50", 1135, y, 140)]
    lines += [line("Final Expense", 880, 1550, 200), line("₹421.00", 880, 1600, 170)]
    draft = screenshot.read(db, lines)
    assert draft["total_inr"] == 421 and [p["amount_inr"] for p in draft["people"]] == [210.5, 210.5]
    assert draft["payer_is_me"] is None


def test_rupee_sign_read_as_a_digit_is_repaired(db):
    draft = screenshot.read(db, column(
        "sam paid 2900.00", "You owe 2300.00", "sam owes 2300.00", "Test owes 2300.00"))
    assert draft["total_inr"] == 900 and draft["my_share_inr"] == 300


def test_an_unknown_screen_is_refused(client):
    res = client.post("/api/v1/splits/read-screenshot", json={"lines": column("Hello", "world")})
    assert res.status_code == 422


def test_only_some_rupee_signs_read_as_seven(db):
    lines = [line("Total: ₹600", 340, 350),
             *_gpay_row(880, "Test Asha", "Unpaid", "7100.00"),
             *_gpay_row(1075, "Test Ravi", "Paid", "₹275.00"),
             *_gpay_row(1270, "You", "Sent this request", "7225.00")]
    draft = screenshot.read(db, lines)
    assert [p["amount_inr"] for p in draft["people"]] == [100, 275, 225]
    assert draft["warnings"] == []


def test_photo_of_a_table_with_no_heading_and_lost_decimal_points(db):
    lines = []
    for i, (name, share) in enumerate([("Test Asha", "21050"), ("Test Ravi", "210.50")]):
        y = 250 + i * 105
        lines += [line(name, 90, y, 200), line("72000", 650, y, 120), line(share, 1135, y, 140)]
    lines += [line("Final Expense", 880, 1550, 200), line("421.00", 880, 1600, 170)]
    draft = screenshot.read(db, lines)
    assert [p["amount_inr"] for p in draft["people"]] == [210.5, 210.5]
    assert not any("add up" in warning for warning in draft["warnings"])


def test_two_payments_of_one_amount_are_left_to_the_user(db):
    lines = [line("Sample", 400, 50), line("Total: ₹600", 340, 350),
             *_gpay_row(880, "Test Asha", "Unpaid", "₹300.00"),
             *_gpay_row(1075, "You", "Sent this request", "₹300.00")]
    for merchant in ("Shop One", "Shop Two"):
        db.add(Transaction(source="sms", issuer="HDFC", card_type="account", transaction_type="debit",
                           amount_paise=60000, merchant_clean=merchant, transacted_at_utc=datetime.utcnow()))
    db.commit()
    draft = screenshot.read(db, lines)
    assert draft["match"] is None and len(draft["matches"]) == 2


def _paid(db, paise, merchant="Shop One"):
    bill = Transaction(source="sms", issuer="HDFC", card_type="credit", transaction_type="debit", amount_paise=paise,
                       merchant_clean=merchant, transacted_at_utc=datetime(2026, 12, 28, 10))
    db.add(bill)
    db.commit()
    return bill


def test_a_lost_space_does_not_lose_your_share(db):
    bill = _paid(db, 90000)
    draft = screenshot.read(db, column(
        "Sample Diner", "900.00", "Added by you on 28 Dec 2026", "You paid900.00",
        "You owe300.00", "sam owes 300.00", "Test A. owes T300.00"))
    assert draft["payer_is_me"] is True and draft["my_share_inr"] == 300 and draft["match"]["txn_id"] == bill.id
    assert [p["name"] for p in draft["people"]] == ["You", "sam", "Test A."] and draft["warnings"] == []


def test_you_paid_is_the_user_even_with_no_share_of_yours(db):
    draft = screenshot.read(db, column("You paid 900.00", "sam owes 900.00"))
    assert draft["payer_is_me"] is True and draft["payer"] is None


def test_a_bill_typed_without_its_paise_finds_the_payment(db, client):
    bill = _paid(db, 90040)
    lines = column("Sample Diner", "900.00", "Added by you on 28 Dec 2026", "You paid 900.00",
                   "You owe 450.00", "sam owes 450.00")
    draft = screenshot.read(db, lines)
    assert draft["match"]["txn_id"] == bill.id and draft["my_share_inr"] == 450.4 and len(draft["warnings"]) == 1
    saved = client.post(f"/api/v1/splits/{bill.id}", json={
        "my_share_inr": 450.4, "people": [{"name": "sam", "amount_inr": 450}]})
    assert saved.status_code == 200
    _paid(db, 90060, "Shop Two")  # now it could be either
    assert screenshot.read(db, lines)["match"] is None
    exact = _paid(db, 90000, "Shop Three")
    assert screenshot.read(db, lines)["match"]["txn_id"] == exact.id


def test_a_split_started_from_a_payment_looks_at_no_other(db, client):
    opened, _ = _paid(db, 90040), _paid(db, 90000, "Shop Two")
    lines = column("Sample Diner", "900.00", "Added by you on 28 Dec 2026", "You paid 900.00",
                   "You owe 450.00", "sam owes 450.00")
    draft = client.post("/api/v1/splits/read-screenshot", json={"lines": lines, "txn_id": opened.id}).json()
    assert draft["match"]["txn_id"] == opened.id and draft["my_share_inr"] == 450.4
    other = _paid(db, 50000, "Shop Three")
    draft = client.post("/api/v1/splits/read-screenshot", json={"lines": lines, "txn_id": other.id}).json()
    assert draft["match"] is None and draft["my_share_inr"] == 450


def test_splitting_can_file_the_payment_too(db, client):
    bill = _paid(db, 90000)
    body = {"my_share_inr": 450, "people": [{"name": "sam", "amount_inr": 450}]}
    refused = client.post(f"/api/v1/splits/{bill.id}", json={**body, "category": "Nonsense"})
    db.refresh(bill)
    assert refused.status_code == 422 and not bill.is_split
    client.post(f"/api/v1/splits/{bill.id}", json={**body, "category": "food & dining"})
    db.refresh(bill)
    assert (bill.is_split, bill.category, bill.needs_review) == (True, "Food & Dining", False)
    client.post(f"/api/v1/splits/{bill.id}/just-me", json={"category": "Grocery"})
    db.refresh(bill)
    assert (bill.is_split, bill.category) == (False, "Grocery")
    assert client.post(f"/api/v1/splits/{bill.id}/just-me").json()["category"] == "Grocery"


def test_a_zero_read_as_a_letter_keeps_the_person(db, client):
    bill = _paid(db, 30000)
    lines = [{"text": t, "left": l, "right": r, "top": y, "bottom": y + 32} for t, l, r, y in [
        ("Oslo cafe", 460, 620, 200), ("Total: 7300", 390, 690, 400),
        ("Sam Sample", 270, 510, 600), ("100.00", 846, 1006, 620), ("Unpaid", 270, 390, 650),
        ("Olive Otto", 270, 510, 800), ("1O0.0O", 846, 1006, 820), ("Paid", 270, 340, 850),
        ("You", 270, 340, 1000), ("100.00", 846, 1006, 1020), ("Sent this request", 270, 570, 1050)]]
    draft = client.post("/api/v1/splits/read-screenshot", json={"lines": lines, "txn_id": bill.id}).json()
    assert [(p["name"], p["amount_inr"]) for p in draft["people"]] == [
        ("Sam Sample", 100), ("Olive Otto", 100), ("You", 100)]
    assert (draft["total_inr"], draft["title"], draft["warnings"]) == (300, "Oslo cafe", [])
