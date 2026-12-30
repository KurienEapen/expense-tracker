from datetime import datetime

from app.models.transaction import Transaction


def _txn(db, merchant, category, source="auto", kind="debit", review=False):
    txn = Transaction(source="sms", issuer="HDFC", card_type="account", transaction_type=kind,
                      amount_paise=20000, currency="INR", merchant_raw=merchant, merchant_clean=merchant,
                      category=category, review_source=source, needs_review=review,
                      transacted_at_utc=datetime.utcnow(), status="settled")
    db.add(txn)
    db.commit()
    return txn


def test_a_rule_changes_only_that_merchant_and_never_a_hand_picked_entry(client, db):
    waiting = _txn(db, "Uber", "Uncategorized", review=True)
    automatic = _txn(db, " UBER ", "Shopping & E-Commerce")
    by_hand = _txn(db, "Uber", "Food & Dining", source="user")
    part_of_name = _txn(db, "Rubery Books", "Shopping & E-Commerce")
    longer_name = _txn(db, "Uber Eats", "Food & Dining")

    res = client.post("/api/v1/rules/merchant", json={"merchant_pattern": "uber", "target_category": "Travel & Commute"})
    assert res.status_code == 200
    assert (res.json()["matched_count"], res.json()["updated_count"]) == (3, 2)
    db.expire_all()
    assert waiting.category == automatic.category == "Travel & Commute" and not waiting.needs_review
    assert by_hand.category == longer_name.category == "Food & Dining"
    assert part_of_name.category == "Shopping & E-Commerce"


def test_a_rule_leaves_a_linked_repayment_alone(client, db):
    client.post("/api/v1/people/opening", json={"name": "Priya Sample", "amount_inr": 500})
    money = _txn(db, "Priya Sample", "Uncategorized", kind="credit", review=True)
    assert client.post(f"/api/v1/transactions/{money.id}/repayment").status_code == 200
    client.post("/api/v1/rules/merchant", json={"merchant_pattern": "priya sample", "target_category": "Gifts"})
    db.expire_all()
    assert money.category == "Repayments"
    assert client.get("/api/v1/people").json()["owed_to_me_inr"] == 300


def test_a_rule_whose_name_matches_nothing_says_so(client, db):
    _txn(db, "Uber India", "Uncategorized", review=True)
    res = client.post("/api/v1/rules/merchant", json={"merchant_pattern": "uber", "target_category": "Travel & Commute"})
    assert (res.json()["matched_count"], res.json()["updated_count"]) == (0, 0)
