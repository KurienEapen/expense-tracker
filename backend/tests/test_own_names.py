from datetime import datetime

from app.models.merchant_rule import MerchantRule
from app.models.transaction import Transaction


def _txn(db, who=None, amount=100, day=1, category="Uncategorized", kind="debit"):
    txn = Transaction(source="sms", issuer="BankA", card_type="credit", transaction_type=kind,
                      amount_paise=amount * 100, merchant_clean=who, merchant_raw=who, category=category,
                      status="settled", needs_review=category == "Uncategorized",
                      transacted_at_utc=datetime(2026, 12, day, 8))
    db.add(txn)
    db.commit()
    return txn


def _details(client, txn, **body):
    return client.put(f"/api/v1/transactions/{txn.id}/details", json=body)


def test_a_name_and_note_belong_to_one_entry(client, db):
    ride, gift = _txn(db, "Mr Sample Driver", 212), _txn(db, "Mr Sample Driver", 500, 2)
    blank = _txn(db, None, 904, 3)
    row = _details(client, ride, name="  Rapido ", note="airport drop").json()
    assert (row["own_name"], row["merchant_clean"], row["notes"]) == ("Rapido", "Mr Sample Driver", "airport drop")
    assert row["suggested_category"] == "Travel & Commute"  # known the first time
    _details(client, blank, name="Lulu")
    rows = {t["id"]: t["own_name"] for t in client.get("/api/v1/transactions").json()}
    assert rows == {ride.id: "Rapido", gift.id: None, blank.id: "Lulu"}

    find = lambda **q: [t["id"] for t in client.get("/api/v1/transactions", params=q).json()]
    assert find(search="rapido") == find(search="airport") == find(merchant="Rapido") == [ride.id]
    assert find(merchant="Mr Sample Driver") == [gift.id]
    assert find(sort="name", order="asc") == [blank.id, gift.id, ride.id]
    merchants = client.get("/api/v1/analytics/spending").json()["merchants"]
    assert {m["name"]: m["amount"] for m in merchants} == {"Lulu": 904, "Mr Sample Driver": 500, "Rapido": 212}

    # What is left out stays; what is emptied goes back to the bank's name
    assert _details(client, ride, note="").json()["own_name"] == "Rapido"
    cleared = _details(client, ride, name="").json()
    assert (cleared["own_name"], cleared["notes"]) == (None, None)
    assert _details(client, ride, name="x" * 81).status_code == 422
    assert client.put("/api/v1/transactions/99999/details", json={"name": "x"}).status_code == 404


def test_a_named_entry_teaches_its_own_name_and_not_the_banks(client, db):
    first, second, plain = _txn(db, "Sample Traders"), _txn(db, "Sample Traders", day=2), _txn(db, "Sample Traders", day=3)
    for t in (first, second):
        _details(client, t, name="Office Lunch")
        client.post(f"/api/v1/categories/{t.id}/assign", json={"category": "Gifts"})
    assert db.query(MerchantRule).count() == 0
    waiting = client.get("/api/v1/categories/unreviewed").json()
    assert [(t["id"], t["suggested_category"]) for t in waiting] == [(plain.id, None)]
    assert client.get("/api/v1/transactions/names").json() == ["Office Lunch"]
    ask = lambda name: client.get("/api/v1/transactions/names/category", params={"name": name}).json()["category"]
    assert ask("office lunch") == "Gifts" and ask("Nobody Knows") is None


def test_history_covers_every_spelling_of_a_name_for_twelve_months(client, db):
    from datetime import timedelta
    from app.models.people import Person, PersonAlias
    person = Person(name="Asha", kind="person")
    person.aliases = [PersonAlias(alias="asha sample"), PersonAlias(alias="a sample")]
    db.add(person)
    first, second = _txn(db, "Asha Sample", 100), _txn(db, "A Sample", 200)
    back, old, ride = _txn(db, "Asha Sample", 50, kind="credit"), _txn(db, "A Sample", 900), _txn(db, "A Sample", 70)
    blank = _txn(db, None, 40)
    now = datetime.utcnow()
    for t in (first, second, back, ride, blank):
        t.transacted_at_utc = now - timedelta(days=2)
    old.transacted_at_utc = now - timedelta(days=400)
    db.commit()
    _details(client, ride, name="Rapido")

    ask = lambda t: client.get(f"/api/v1/transactions/{t.id}/history").json()
    seen = ask(first)
    assert (seen["name"], seen["paid"], seen["received"]) == (
        "Asha", {"count": 2, "amount_inr": 300}, {"count": 1, "amount_inr": 50})
    listed = client.get("/api/v1/transactions", params={"named": "asha", "from": seen["from"], "to": seen["to"]}).json()
    assert {t["id"] for t in listed} == {first.id, second.id, back.id}
    totals = client.get("/api/v1/transactions/totals", params={"named": "Asha"}).json()
    assert totals["count"] == 4  # with the older one
    assert ask(ride)["paid"] == {"count": 1, "amount_inr": 70}
    assert ask(blank) == {"name": None}
    # The bank's spelling is no longer what those rows show
    assert client.get("/api/v1/transactions", params={"named": "A Sample"}).json() == []


def test_a_named_entry_keeps_the_right_icon(client, db):
    from app.models.people import Person
    db.add_all([Person(name="Asha Sample", kind="business"), Person(name="Mr Sample Driver", kind="person"),
                Person(name="Ravi Sample", kind="person")])
    shop, ride, friend, blank, plain = (_txn(db, "Asha Sample"), _txn(db, "Mr Sample Driver"), _txn(db, "Asha Sample"),
                                        _txn(db, None), _txn(db, "Ravi Sample"))
    for t in (shop, ride, friend, blank, plain):
        t.card_type = "account"
    db.commit()
    for t, name in ((shop, "Corner Butcher"), (ride, "Rapido"), (friend, "Ravi Sample"), (blank, "Car Instalment")):
        _details(client, t, name=name)
    kinds = {t["id"]: t["shown_kind"] for t in client.get("/api/v1/transactions").json()}
    assert kinds == {shop.id: "business", ride.id: "business", friend.id: "person", blank.id: None, plain.id: "person"}
    find = lambda payee: {t["id"] for t in client.get("/api/v1/transactions", params={"payee": payee}).json()}
    assert find("businesses") == {shop.id, ride.id}
    assert find("people") == {friend.id, plain.id}
    assert find("unmarked") == {blank.id}


def test_a_renamed_entry_is_marked_on_its_own(client, db):
    from app.models.people import Person
    db.add(Person(name="Asha Sample", kind="business"))
    named, other = _txn(db, "Asha Sample"), _txn(db, "Asha Sample", day=2)
    kinds = lambda: {t["id"]: t["shown_kind"] for t in client.get("/api/v1/transactions").json()}
    assert _details(client, named, name="Ravi", kind="person").json()["own_kind"] == "person"
    assert kinds() == {named.id: "person", other.id: "business"}
    assert _details(client, named, note="lunch").json()["shown_kind"] == "person"  # left out, so kept
    # It was said of that name, so another name starts afresh; so does the bank's own
    assert _details(client, named, name="Corner Butcher").json()["own_kind"] is None
    _details(client, named, kind="person")
    assert _details(client, named, name="").json()["shown_kind"] == "business"
    assert _details(client, named, kind="person").json()["own_kind"] is None  # not this entry's to say
    assert _details(client, named, kind="robot").status_code == 422
