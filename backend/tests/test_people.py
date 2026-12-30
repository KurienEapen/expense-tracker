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
