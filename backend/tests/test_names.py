from datetime import datetime

from app.models.transaction import Transaction


def _txn(db, merchant, kind="debit"):
    txn = Transaction(source="sms", issuer="HDFC", card_type="account", transaction_type=kind, amount_paise=10000,
                      merchant_clean=merchant, category="Uncategorized", status="settled",
                      transacted_at_utc=datetime(2026, 12, 1))
    db.add(txn)
    db.commit()
    return txn


def _add(client, name, amount=100):
    return client.post("/api/v1/people/opening", json={"name": name, "amount_inr": amount}).json()["id"]


def _listed(client, **params):
    return {t["merchant_clean"]: t["person_name"] for t in client.get("/api/v1/transactions", params=params).json()}


def test_a_chosen_name_shows_on_bank_entries_and_search_finds_it(client, db):
    bank = _txn(db, "Testy Abra")
    _txn(db, "Testy Other")
    ben = _add(client, "Testy Rowan")
    client.post("/api/v1/people/link", json={"txn_id": bank.id, "person_id": ben})
    renamed = client.post(f"/api/v1/people/{ben}/name", json={"name": "Benji"}).json()
    assert renamed["name"] == "Benji" and "testy rowan" in renamed["aliases"]  # the old name moves across
    assert _listed(client) == {"Testy Abra": "Benji", "Testy Other": None}
    assert list(_listed(client, search="benji")) == ["Testy Abra"]

    client.delete(f"/api/v1/people/{ben}/aliases", params={"alias": "testy abra"})
    assert _listed(client)["Testy Abra"] is None


def test_merging_adds_balances_and_a_taken_name_is_refused(client, db):
    one, two = _add(client, "Asha One", 100), _add(client, "Asha Two", 50)
    res = client.post(f"/api/v1/people/{one}/name", json={"name": "Asha Two"})
    assert res.status_code == 422
    merged = client.post(f"/api/v1/people/{one}/merge", json={"other_id": two}).json()
    assert merged["balance_inr"] == 150 and "asha two" in merged["aliases"]
    assert len(client.get("/api/v1/people").json()["people"]) == 1


def test_several_names_merge_at_once_and_can_be_undone(client, db):
    keep, two, three = _add(client, "Asha One", 100), _add(client, "Asha Two", 50), _add(client, "Asha Three", 25)
    client.post(f"/api/v1/people/{two}/aliases", json={"name": "A Two"})
    res = client.post(f"/api/v1/people/{keep}/merge", json={"other_ids": [two, three]}).json()
    assert res["balance_inr"] == 175 and len(client.get("/api/v1/people").json()["people"]) == 1
    assert client.get("/api/v1/names/merges").json()[0]["into"] == "Asha One"

    assert client.post(f"/api/v1/names/merges/{res['batch']}/undo").status_code == 200
    people = {p["name"]: (p["balance_inr"], sorted(p["aliases"])) for p in client.get("/api/v1/people").json()["people"]}
    assert people == {"Asha One": (100, []), "Asha Two": (50, ["a two"]), "Asha Three": (25, [])}
    assert client.get("/api/v1/names/merges").json() == []
    assert client.post(f"/api/v1/names/merges/{res['batch']}/undo").status_code == 422
