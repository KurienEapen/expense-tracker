from datetime import datetime

from app.models.transaction import Transaction
from app.services.payee import guess_kind


def test_guesses_from_the_name_and_how_it_was_paid():
    for name, paid_on, expected in (
            ("Mr Sample Person", {"account"}, "person"), ("Asha Sample K", {"account"}, "person"),
            ("asha nair102", {"account"}, "person"), ("Sample Traders", {"account"}, "business"),
            ("Sample Person", {"credit"}, "business"), ("Sample Person", set(), "person"),
            ("BMTC", {"account"}, "business"), ("SFL IDIV26 27", set(), "business"),
            ("Own account 1234", {"account"}, None), ("0000000000", {"debit"}, None)):
        assert guess_kind(name, paid_on, set()) == expected, name


def test_a_users_choice_beats_the_guess(client, db):
    txn = Transaction(source="sms", issuer="HDFC", card_type="account", transaction_type="debit", amount_paise=100,
                      merchant_clean="Sample Person", category="Uncategorized", status="settled",
                      transacted_at_utc=datetime(2026, 12, 1))
    db.add(txn)
    db.commit()

    def listed(**params):
        rows = client.get("/api/v1/transactions", params=params).json()
        return [(t["person_kind"], t["kind_guessed"]) for t in rows]

    assert listed() == [("person", True)] and listed(payee="people") == [("person", True)]
    assert client.get("/api/v1/names").json() == [] and client.get("/api/v1/people").json()["people"] == []
    client.post("/api/v1/names", json={"name": "Sample Person", "kind": "business"})
    assert listed() == [("business", False)] and listed(payee="people") == []


def test_saved_guesses_can_be_listed_without_crowding_the_owed_page(client, db):
    from app.services.people import match_person, save_guesses
    for name in ("Asha Sample", "Sample Traders"):
        db.add(Transaction(source="sms", issuer="HDFC", card_type="account", transaction_type="debit",
                           amount_paise=100, merchant_clean=name, status="settled",
                           transacted_at_utc=datetime(2026, 12, 1)))
    db.commit()
    assert save_guesses(db) == 2 and save_guesses(db) == 0
    names = client.get("/api/v1/names").json()
    assert [(n["name"], n["kind"], n["guessed"]) for n in names] == [
        ("Asha Sample", "person", True), ("Sample Traders", "business", True)]
    assert client.get("/api/v1/people").json()["people"] == []
    assert match_person(db, "Asha Other") == (None, False)

    client.post(f"/api/v1/names/{names[0]['id']}", json={"kind": "person"})
    assert [p["name"] for p in client.get("/api/v1/people").json()["people"]] == ["Asha Sample"]
