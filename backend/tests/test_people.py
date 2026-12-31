from datetime import datetime

from app.categorizer.service import assign_category
from app.models.merchant_rule import MerchantRule
from app.models.transaction import Transaction
from app.services.people import should_ask_split


def _txn(db, amount=1000.0, kind="debit", merchant="Sample Mandi", category="Food & Dining", card="account"):
    txn = Transaction(source="sms", issuer="HDFC", card_type=card, transaction_type=kind,
                      amount_paise=int(amount * 100), currency="INR", merchant_raw=merchant,
                      merchant_clean=merchant, category=category, transacted_at_utc=datetime.utcnow(),
                      status="settled")
    db.add(txn)
    db.commit()
    return txn


def _people(client):
    return client.get("/api/v1/people").json()


def test_balance_nets_two_lunches_a_friends_lunch_and_one_payment(client, db):
    for amount, theirs in ((1000, 500), (1200, 600)):
        bill = _txn(db, amount)
        res = client.post(f"/api/v1/splits/{bill.id}", json={
            "my_share_inr": amount - theirs, "people": [{"name": "Test Ravi", "amount_inr": theirs}]})
        assert res.status_code == 200 and res.json()["unassigned_inr"] == 0
    ravi = _people(client)["people"][0]
    client.post("/api/v1/splits/friend-paid", json={"person_id": ravi["id"], "my_share_inr": 300})
    assert _people(client)["owed_to_me_inr"] == 800
    spent = client.get("/api/v1/transactions/stats/summary").json()["total_spend_inr"]
    assert spent == 500 + 600 + 300

    money = _txn(db, 800, "credit", "Test Ravi K", "Uncategorized")
    listed = next(t for t in client.get("/api/v1/transactions").json() if t["id"] == money.id)
    assert listed["is_repayment_candidate"]
    client.post(f"/api/v1/people/{ravi['id']}/payment", json={"txn_id": money.id})
    after = _people(client)
    assert after["owed_to_me_inr"] == 0 and after["i_owe_inr"] == 0
    assert client.get("/api/v1/transactions/stats/summary").json()["total_spend_inr"] == spent

    entry = after["people"][0]["entries"]
    link = next(e for e in entry if e["kind"] == "payment")
    client.delete(f"/api/v1/people/entries/{link['id']}")
    assert _people(client)["owed_to_me_inr"] == 800
    db.refresh(money)
    assert money.category == "Uncategorized"


def test_only_my_share_leaves_the_rest_unassigned_and_write_off_is_spending(client, db):
    bill = _txn(db, 6000)
    client.post(f"/api/v1/splits/{bill.id}", json={"my_share_inr": 900})
    assert _people(client)["unassigned_inr"] == 5100
    client.post(f"/api/v1/splits/{bill.id}", json={
        "my_share_inr": 900, "people": [{"name": "Test Asha", "amount_inr": 100}]})
    asha = _people(client)["people"][0]
    client.post(f"/api/v1/people/{asha['id']}/settle-rest")
    assert client.get("/api/v1/transactions/stats/summary").json()["total_spend_inr"] == 1000


def test_first_name_is_only_a_suggestion_and_close_spellings_stay_apart(client, db):
    client.post("/api/v1/people", json={"name": "Jahan"})
    client.post("/api/v1/people", json={"name": "Test Ben"})
    assert client.get("/api/v1/people/match", params={"name": "Jahen"}).json()["person_id"] is None
    guess = client.get("/api/v1/people/match", params={"name": "Test Other"}).json()
    assert guess["person_id"] and guess["confirmed"] is False


def test_shares_cannot_exceed_the_bill(client, db):
    bill = _txn(db, 500)
    res = client.post(f"/api/v1/splits/{bill.id}", json={
        "my_share_inr": 300, "people": [{"name": "Test Asha", "amount_inr": 300}]})
    assert res.status_code == 422
    assert _people(client)["people"] == []


def test_food_always_asks_but_other_places_go_quiet_after_two_just_me(client, db):
    for category, expected in (("Food & Dining", True), ("Shopping & E-Commerce", False)):
        merchant = f"Place {category}"
        for _ in range(2):
            old = _txn(db, 400, merchant=merchant, category=category)
            client.post(f"/api/v1/splits/{old.id}/just-me")
        assert should_ask_split(db, _txn(db, 400, merchant=merchant, category=category)) is expected
    assert not should_ask_split(db, _txn(db, 349, merchant="New Place"))


def test_shop_is_remembered_on_the_second_pick_and_a_person_is_not(db):
    for merchant, remembered in (("Sample Traders", True), ("Test Person Name", False)):
        first, second = (_txn(db, merchant=merchant, category="Uncategorized") for _ in range(2))
        assign_category(db, first, "Grocery", False, False)
        assert not db.query(MerchantRule).filter_by(pattern=merchant.lower()).first()
        assign_category(db, second, "Grocery", False, False)
        assert bool(db.query(MerchantRule).filter_by(pattern=merchant.lower()).first()) is remembered


def test_undo_removes_a_friend_paid_entry_and_an_ignored_bill_owes_nothing(client, db):
    client.post("/api/v1/splits/friend-paid", json={"name": "Test Asha", "my_share_inr": 300})
    entry = _people(client)["people"][0]["entries"][0]
    assert client.delete(f"/api/v1/people/entries/{entry['id']}").status_code == 200
    assert _people(client)["i_owe_inr"] == 0 and db.query(Transaction).count() == 0

    bill = _txn(db, 1000)
    client.post(f"/api/v1/splits/{bill.id}", json={
        "my_share_inr": 500, "people": [{"name": "Test Asha", "amount_inr": 500}]})
    client.post(f"/api/v1/categories/{bill.id}/dismiss-non-transactional")
    assert _people(client)["owed_to_me_inr"] == 0


def test_opening_balance_moves_the_balance_but_not_spending(client, db):
    res = client.post("/api/v1/people/opening", json={"name": "Test Asha", "amount_inr": 500, "note": "Splitwise"})
    assert res.json()["balance_inr"] == 500
    client.post("/api/v1/people/opening", json={"name": "Test Asha", "amount_inr": 200, "they_owe_me": False})
    assert _people(client)["owed_to_me_inr"] == 300
    assert client.get("/api/v1/transactions/stats/summary").json()["total_spend_inr"] == 0


def test_splitting_an_older_bill_does_not_count_carried_shares_twice(client, db):
    from datetime import timedelta
    bill = _txn(db, 1000)
    bill.transacted_at_utc = datetime.utcnow() - timedelta(days=10)
    paid_back = _txn(db, 250, "credit", "Ravi K", "Repayments")
    db.commit()
    client.post("/api/v1/people/opening", json={"name": "Asha Sample", "amount_inr": 400})
    body = {"my_share_inr": 450, "people": [
        {"name": "Asha Sample", "amount_inr": 300, "paid": False},
        {"name": "Ravi Sample", "amount_inr": 250, "paid": True}]}
    for _ in range(2):  # saving again changes nothing
        assert client.post(f"/api/v1/splits/{bill.id}", json=body).status_code == 200
        balances = {p["name"]: p["balance_inr"] for p in _people(client)["people"]}
        assert balances == {"Asha Sample": 400, "Ravi Sample": 0}
    ravi = next(p for p in _people(client)["people"] if p["name"] == "Ravi Sample")
    assert [e["txn_id"] for e in ravi["entries"] if e["kind"] == "payment"] == [paid_back.id]

    client.post(f"/api/v1/splits/{bill.id}/just-me")
    balances = {p["name"]: p["balance_inr"] for p in _people(client)["people"]}
    assert balances == {"Asha Sample": 400, "Ravi Sample": 0}
    assert _people(client)["owed_to_me_inr"] == 400


def test_a_category_picked_by_hand_stops_the_repayment_question(client, db):
    client.post("/api/v1/splits/friend-paid", json={"name": "Ravi Sample", "my_share_inr": 300})
    sent = _txn(db, 300, "debit", "Ravi Sample", "Uncategorized")
    asked = lambda: next(t for t in client.get("/api/v1/transactions").json() if t["id"] == sent.id)["is_repayment_candidate"]
    assert asked()
    client.post(f"/api/v1/categories/{sent.id}/assign", json={"category": "Food & Dining"})
    assert not asked()


def test_undoing_a_share_marked_paid_leaves_no_debt_behind(client, db):
    from datetime import timedelta
    bill, other = _txn(db, 1000), _txn(db, 600)
    bill.transacted_at_utc = datetime.utcnow() - timedelta(days=2)
    receipt = _txn(db, 500, "credit", "Asha Sample", "Uncategorized")
    shares = lambda *names: {"my_share_inr": 0, "people": [
        {"name": n, "amount_inr": a, "paid": True} for n, a in names]}
    # Asha's payment is in the ledger; Ravi was only marked as paid
    client.post(f"/api/v1/splits/{bill.id}", json=shares(("Asha Sample", 500), ("Ravi Sample", 500)))
    client.post(f"/api/v1/splits/{other.id}", json=shares(("Ravi Sample", 300)))
    db.refresh(receipt)
    assert receipt.category == "Repayments"

    for person in _people(client)["people"]:
        share = next(e for e in person["entries"] if e["kind"] == "share" and e["txn_id"] == bill.id)
        assert client.delete(f"/api/v1/people/entries/{share['id']}").status_code == 200
    after = _people(client)
    assert {p["name"]: p["balance_inr"] for p in after["people"]} == {"Asha Sample": 0, "Ravi Sample": 0}
    # Ravi's other bill keeps both its share and its payment
    ravi = next(p for p in after["people"] if p["name"] == "Ravi Sample")
    assert sorted(e["kind"] for e in ravi["entries"]) == ["cash", "share"]
    db.refresh(receipt)
    assert receipt.category == "Uncategorized" and receipt.needs_review


def test_undoing_a_share_of_an_older_bill_puts_back_the_carried_balance(client, db):
    from datetime import timedelta
    bill = _txn(db, 1000)
    bill.transacted_at_utc = datetime.utcnow() - timedelta(days=10)
    db.commit()
    client.post("/api/v1/people/opening", json={"name": "Asha Sample", "amount_inr": 400})
    client.post(f"/api/v1/splits/{bill.id}", json={
        "my_share_inr": 700, "people": [{"name": "Asha Sample", "amount_inr": 300}]})
    asha = _people(client)["people"][0]
    assert asha["balance_inr"] == 400
    share = next(e for e in asha["entries"] if e["kind"] == "share")
    client.delete(f"/api/v1/people/entries/{share['id']}")
    assert _people(client)["people"][0]["balance_inr"] == 400


def test_removing_a_split_bill_also_releases_the_payment_linked_to_it(client, db):
    from datetime import timedelta
    bill = _txn(db, 1000)
    bill.transacted_at_utc = datetime.utcnow() - timedelta(days=2)
    receipt = _txn(db, 500, "credit", "Asha Sample", "Uncategorized")
    client.post(f"/api/v1/splits/{bill.id}", json={
        "my_share_inr": 500, "people": [{"name": "Asha Sample", "amount_inr": 500, "paid": True}]})
    client.post(f"/api/v1/categories/{bill.id}/dismiss-non-transactional")
    after = _people(client)
    assert after["i_owe_inr"] == 0 and after["owed_to_me_inr"] == 0
    db.refresh(receipt)
    assert receipt.category == "Uncategorized" and receipt.needs_review


def test_a_shared_first_name_needs_the_person_named_before_a_repayment_counts(client, db):
    bill = _txn(db, 2000)
    client.post(f"/api/v1/splits/{bill.id}", json={
        "my_share_inr": 1000, "people": [{"name": "Priya Sample", "amount_inr": 1000}]})
    priya = _people(client)["people"][0]
    money = _txn(db, 700, "credit", "PRIYA OTHER", "Uncategorized")
    owed = lambda: _people(client)["owed_to_me_inr"]

    listed = client.get(f"/api/v1/transactions/{money.id}").json()
    assert listed["is_repayment_candidate"] and listed["repayment_confirmed"] is False
    assert (listed["repayment_person_id"], listed["repayment_person_name"]) == (priya["id"], "Priya Sample")

    # One tap that never named her must not touch her balance or hide the receipt
    refused = client.post(f"/api/v1/transactions/{money.id}/repayment")
    assert refused.status_code == 409 and "Priya Sample" in refused.json()["detail"]
    assert owed() == 1000
    db.refresh(money)
    assert money.category == "Uncategorized"

    res = client.post(f"/api/v1/transactions/{money.id}/repayment", json={"person_id": priya["id"]})
    assert res.status_code == 200 and res.json()["category"] == "Repayments"
    assert owed() == 300
    # A second tap changes nothing
    client.post(f"/api/v1/transactions/{money.id}/repayment", json={"person_id": priya["id"]})
    assert owed() == 300


def test_an_exact_name_is_still_one_tap(client, db):
    bill = _txn(db, 2000)
    client.post(f"/api/v1/splits/{bill.id}", json={
        "my_share_inr": 1000, "people": [{"name": "Priya Sample", "amount_inr": 1000}]})
    money = _txn(db, 700, "credit", "PRIYA SAMPLE", "Uncategorized")
    assert client.get(f"/api/v1/transactions/{money.id}").json()["repayment_confirmed"] is True
    assert client.post(f"/api/v1/transactions/{money.id}/repayment").status_code == 200
    assert _people(client)["owed_to_me_inr"] == 300


def test_a_paid_share_prefers_the_receipt_with_the_full_name(client, db):
    from datetime import timedelta
    bill = _txn(db, 1000)
    bill.transacted_at_utc = datetime.utcnow() - timedelta(days=3)
    other = _txn(db, 500, "credit", "Priya Other", "Uncategorized")
    other.transacted_at_utc = datetime.utcnow() - timedelta(days=1)
    hers = _txn(db, 500, "credit", "Priya Sample", "Uncategorized")
    client.post(f"/api/v1/splits/{bill.id}", json={
        "my_share_inr": 500, "people": [{"name": "Priya Sample", "amount_inr": 500, "paid": True}]})
    entries = _people(client)["people"][0]["entries"]
    assert [e["txn_id"] for e in entries if e["kind"] == "payment"] == [hers.id]


def test_a_time_is_shown_only_when_it_is_known(client, db):
    from app.services.spend import IST

    def paid(**extra):
        bill = client.post("/api/v1/splits/friend-paid", json={
            "name": "Ravi Sample", "my_share_inr": 300, "day": "2026-12-20", **extra}).json()
        row = client.get(f"/api/v1/transactions/{bill['txn_id']}").json()
        when = datetime.fromisoformat(row["transacted_at_utc"].replace("Z", "+00:00")).replace(tzinfo=None) + IST
        return row["has_time"], when.strftime("%Y-%m-%d %H:%M")

    assert paid() == (False, "2026-12-20 12:00")
    assert paid(at="21:15") == (True, "2026-12-20 21:15")
    assert paid(at="12:00") == (True, "2026-12-20 12:00")
    assert paid(at="00:00") == (True, "2026-12-20 00:00")
    # Closing a balance happens on a day, not at a moment worth showing
    ravi = _people(client)["people"][0]
    client.post(f"/api/v1/people/{ravi['id']}/payment", json={"amount_inr": 1500, "received": False})
    client.post(f"/api/v1/people/{ravi['id']}/settle-rest")
    written = db.query(Transaction).filter(Transaction.merchant_clean.like("Written off%")).one()
    assert client.get(f"/api/v1/transactions/{written.id}").json()["has_time"] is False
