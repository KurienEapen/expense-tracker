from datetime import datetime, timedelta

from app.models.transaction import Transaction


def _txn(db, issuer, last4, kind, amount, when, category="Uncategorized", who=None, source="auto"):
    txn = Transaction(source="sms", issuer=issuer, card_type="account", card_last4=last4, transaction_type=kind,
                      amount_paise=amount * 100, merchant_clean=who, category=category, status="settled",
                      review_source=source, needs_review=category == "Uncategorized",
                      transacted_at_utc=when if isinstance(when, datetime) else datetime(2026, *when, 8))
    db.add(txn)
    db.commit()
    return txn


def _setup(client):
    res = client.post("/api/v1/pot-accounts", json={
        "issuer": "BankB", "card_last4": "2222", "kind": "set_aside", "monthly_inr": 1000})
    assert res.status_code == 200
    return res.json()["id"]


def _fund(client):
    return client.get("/api/v1/pot-accounts").json()["pots"][0]


def _figures(client):
    f = _fund(client)
    return f["in_inr"], f["used_inr"], f["left_inr"], f["to_put_back_inr"]


def _spent(client, **params):
    return client.get("/api/v1/transactions/totals", params=params).json()["spent_inr"]


def _assign(client, txn, category):
    assert client.post(f"/api/v1/categories/{txn.id}/assign", json={"category": category}).status_code == 200


def test_money_set_aside_counts_once_and_payouts_do_not_count_again(client, db):
    sent = _txn(db, "BankA", "1111", "debit", 1000, (11, 3), "Self Transfer")
    came = _txn(db, "BankB", "2222", "credit", 1000, (11, 3), "Self Transfer")
    # Put back from before the ledger began, under the bank's other sender name
    back_out = _txn(db, "BankA", "1111", "debit", 5000, (11, 3), "Self Transfer")
    back_in = _txn(db, "BankBUPI", "2222", "credit", 5000, (11, 3), "Self Transfer")
    given = _txn(db, "BankB", "2222", "debit", 300, (11, 13), "Donation", "Test Relative")
    other_bank = _txn(db, "BankC", "2222", "debit", 40, (11, 14), "Grocery", "Corner Shop")
    assert _spent(client) == 340

    pot_id = _setup(client)
    for t in (sent, came, back_out, back_in, given, other_bank):
        db.refresh(t)
    assert [t.category for t in (sent, came, back_out, back_in, given)] == [
        "Set aside", "Self Transfer", "Self Transfer", "Self Transfer", "Donation"]
    assert _figures(client) == (1000, 300, 700, 0)
    given.notes = "School fees"
    db.commit()
    assert [(p["name"], p["amount_inr"], p["notes"]) for p in _fund(client)["payouts"]] == [("Test Relative", 300, "School fees")]

    # Every total agrees
    assert _spent(client) == 1040 and _spent(client, kind="spending") == 1040
    summary = client.get("/api/v1/transactions/summary").json()
    assert summary["total_spend_inr"] == 1040
    assert {c["category"]: c["amount_inr"] for c in summary["category_breakdown"]} == {"Set aside": 1000, "Grocery": 40}
    assert client.get("/api/v1/analytics/spending").json()["months"][0]["total"] == 1040
    assert client.get("/api/v1/analytics/monthly-trends").json()["cumulative_spend_inr"] == 1040
    rows = {t["id"]: t for t in client.get("/api/v1/transactions").json()}
    assert rows[given.id]["from_set_aside"] and not rows[sent.id]["from_set_aside"]

    client.delete(f"/api/v1/pot-accounts/{pot_id}")
    db.refresh(sent)
    db.refresh(given)
    assert sent.category == "Self Transfer" and given.fund_id is None and _spent(client) == 340


def test_borrowed_money_waits_to_be_put_back(client, db):
    _txn(db, "BankB", "2222", "credit", 1000, (11, 1), "Self Transfer")
    _setup(client)
    lent = _txn(db, "BankB", "2222", "debit", 800, (11, 5), "Investment", "Some Broker")
    part = _txn(db, "BankB", "2222", "credit", 300, (11, 9), "Self Transfer")
    from app.services.pot import apply_pots
    apply_pots(db)
    assert _figures(client) == (1000, 0, 1000, 500)
    # Correcting an entry corrects the figures
    _assign(client, lent, "Donation")
    assert _figures(client) == (1000, 800, 200, 0)
    assert part.category == "Self Transfer" and _spent(client) == 0


def test_a_second_transfer_in_a_month_is_put_back_and_a_correction_stays(client, db):
    from app.services.pot import apply_pots
    first = _txn(db, "BankA", "1111", "debit", 1000, (11, 3), "Self Transfer")
    _txn(db, "BankB", "2222", "credit", 1000, (11, 3), "Self Transfer")
    second = _txn(db, "BankA", "1111", "debit", 1000, (11, 20), "Self Transfer")
    _txn(db, "BankB", "2222", "credit", 1000, (11, 20), "Self Transfer")
    _setup(client)
    db.refresh(first), db.refresh(second)
    assert (first.category, second.category) == ("Set aside", "Self Transfer")
    _assign(client, first, "Self Transfer")
    apply_pots(db)
    db.refresh(first)
    assert first.category == "Self Transfer"
    # An extra amount set aside by hand is not taken for money put back
    _assign(client, second, "Set aside")
    assert _figures(client) == (1000, 0, 1000, 0)


def test_the_monthly_transfer_is_suggested_and_counts_before_it_is_seen_arriving(client, db):
    from app.services.pot import apply_pots
    _txn(db, "BankB", "2222", "debit", 100, (11, 5), "Donation", "Test Relative")
    _setup(client)
    sent = _txn(db, "BankA", "1111", "debit", 1000, (12, 3))
    named = _txn(db, "BankA", "1111", "debit", 1000, (12, 4), who="Mr Someone Else")
    waiting = {t["id"]: t["suggested_category"] for t in client.get("/api/v1/categories/unreviewed").json()}
    assert waiting == {sent.id: "Set aside", named.id: None}
    _assign(client, sent, "Set aside")
    assert _figures(client) == (1000, 100, 900, 0)

    client.put(f"/api/v1/pot-accounts/{_fund(client)['id']}/balance", json={"balance_inr": 5000, "on": "2026-12-01"})
    assert _fund(client)["expected_inr"] == 6000
    # Its arrival, reported later, is the same money
    _txn(db, "BankB", "2222", "credit", 1000, (12, 3), "Self Transfer")
    apply_pots(db)
    assert _figures(client) == (1000, 100, 6000, 0) and _fund(client)["expected_inr"] == 6000
    db.refresh(named)
    assert named.category == "Uncategorized"


def test_balance_is_optional_and_follows_money_in_and_out(client, db):
    from app.services.pot import apply_pots
    now = datetime.utcnow()
    _txn(db, "BankB", "2222", "debit", 100, now - timedelta(days=3), "Donation", "Test Relative")
    pot_id = _setup(client)
    set_balance = lambda **body: client.put(f"/api/v1/pot-accounts/{pot_id}/balance", json=body)
    assert _fund(client)["expected_inr"] is None
    before = _spent(client)
    assert set_balance(balance_inr=50000).json()["expected_inr"] == 50000
    for kind, amount, category in (("credit", 10, "Self Transfer"), ("debit", 2000, "Donation"), ("debit", 20000, "Self Transfer")):
        _txn(db, "BankB", "2222", kind, amount, now + timedelta(minutes=5), category, "Kin")
    apply_pots(db)
    assert _fund(client)["expected_inr"] == 28010 and _fund(client)["to_put_back_inr"] == 20000
    assert _spent(client) == before
    assert set_balance(balance_inr=-1).status_code == 422
    assert set_balance(balance_inr=1, on="2999-01-01").status_code == 422
    assert set_balance().json()["expected_inr"] is None


def test_setup_needs_a_monthly_amount(client, db):
    _txn(db, "BankB", "2222", "debit", 100, (11, 5))
    res = client.post("/api/v1/pot-accounts", json={"issuer": "BankB", "card_last4": "2222", "kind": "set_aside"})
    assert res.status_code == 422 and "each month" in res.json()["detail"]


def test_what_is_left_includes_money_from_before_the_ledger(client, db):
    now = datetime.utcnow()
    _txn(db, "BankA", "1111", "debit", 1000, now - timedelta(days=5), "Self Transfer")
    _txn(db, "BankB", "2222", "credit", 1000, now - timedelta(days=5), "Self Transfer")
    _txn(db, "BankB", "2222", "debit", 300, now - timedelta(days=4), "Donation", "Test Relative")
    pot_id = _setup(client)
    assert _figures(client) == (1000, 300, 700, 0) and _fund(client)["earlier_inr"] == 0
    spent = _spent(client)

    # 8,700 in the bank after the 300 was paid: 8,000 of it was there before
    client.put(f"/api/v1/pot-accounts/{pot_id}/balance", json={"balance_inr": 8700})
    earlier = lambda: _fund(client)["earlier_inr"]
    assert _figures(client) == (1000, 300, 8700, 0) and earlier() == 8000

    later = datetime.utcnow() + timedelta(minutes=1)
    _txn(db, "BankB", "2222", "debit", 200, later, "Donation", "Test Relative")
    _txn(db, "BankB", "2222", "debit", 5000, later, "Self Transfer")
    for t in db.query(Transaction).filter(Transaction.fund_id.is_(None), Transaction.card_last4 == "2222"):
        t.fund_id = pot_id
    db.commit()
    # Paying out lowers it. Borrowing does not, since that comes back
    assert _figures(client) == (1000, 500, 8500, 5000) and earlier() == 8000
    assert _fund(client)["expected_inr"] == 3500
    assert _spent(client) == spent

    # The bank holds less than the entries say: one is missing
    client.put(f"/api/v1/pot-accounts/{pot_id}/balance", json={"balance_inr": 100, "on": (now - timedelta(days=3)).date().isoformat()})
    assert earlier() == -600


def test_an_account_can_be_added_with_what_is_in_it(client, db):
    now = datetime.utcnow()
    _txn(db, "BankB", "2222", "debit", 300, now - timedelta(days=4), "Donation", "Test Relative")
    account = {"issuer": "BankB", "card_last4": "2222", "kind": "set_aside", "monthly_inr": 1000}
    assert client.post("/api/v1/pot-accounts", json={**account, "balance_inr": -1}).status_code == 422
    assert client.post("/api/v1/pot-accounts", json={**account, "balance_inr": 5000}).status_code == 200
    fund = _fund(client)
    assert (fund["left_inr"], fund["used_inr"], fund["earlier_inr"]) == (5000, 300, 5300)
    assert fund["ledger_from"] == (now - timedelta(days=4) + timedelta(hours=5, minutes=30)).date().isoformat()


def test_a_new_balance_says_how_far_it_is_from_the_expected_one(client, db):
    now = datetime.utcnow()
    _txn(db, "BankB", "2222", "debit", 100, now - timedelta(days=9), "Donation", "Test Relative")
    pot_id = _setup(client)
    day = lambda ago: (now + timedelta(hours=5, minutes=30) - timedelta(days=ago)).date().isoformat()

    def save(amount, ago):
        res = client.put(f"/api/v1/pot-accounts/{pot_id}/balance", json={"balance_inr": amount, "on": day(ago)})
        return res.json()["difference_inr"]

    assert save(5000, 8) is None  # the first one has nothing to compare with
    for ago, amount in ((6, 200), (2, 1000)):
        txn = _txn(db, "BankB", "2222", "debit", amount, now - timedelta(days=ago), "Donation", "Test Relative")
        txn.fund_id = pot_id
    db.commit()
    # Only what was paid by that day is taken off
    assert save(4800, 4) == 0
    assert save(3300, 0) == -500
    assert save(3300, 0) == 0
    assert save(9999, 5) is None  # a day before the last balance
