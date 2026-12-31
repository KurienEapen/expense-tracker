from datetime import datetime

from app.categorizer.service import apply_categorization_to_transaction, categorize_all_transactions
from app.models.transaction import Transaction


def _txn(db, amount, month=11, who=None, raw="BIL*NEFT*IN12", last4="111", category="Uncategorized", source="auto", kind="debit"):
    txn = Transaction(source="sms", issuer="BankA", card_type="account", card_last4=last4, transaction_type=kind,
                      amount_paise=amount * 100, merchant_clean=who, merchant_raw=raw, category=category,
                      status="settled", needs_review=category == "Uncategorized", review_source=source,
                      transacted_at_utc=datetime(2026, month, 2, 8))
    db.add(txn)
    db.commit()
    return txn


def _save(client, txn, name, category):
    client.put(f"/api/v1/transactions/{txn.id}/details", json={"name": name})
    client.post(f"/api/v1/categories/{txn.id}/assign", json={"category": category})


def _standing(client, txn, on=True):
    return client.put(f"/api/v1/transactions/{txn.id}/standing", json={"on": on})


def _seen(db, *txns):
    db.expire_all()
    return [(t.own_name, t.category) for t in txns]


def test_only_the_same_standing_instruction_of_that_amount_follows(client, db):
    first, earlier = _txn(db, 9000, 12), _txn(db, 9000)
    others = [_txn(db, 9500), _txn(db, 9000, last4="222"), _txn(db, 9000, raw="UPI/123"),
              _txn(db, 9000, who="Sample Shop"), _txn(db, 9000, kind="credit")]
    before = _seen(db, *others)
    assert client.get(f"/api/v1/transactions/{first.id}/standing").json() == {
        "fits": True, "bank_text": "BIL*NEFT*IN12", "others": 1, "rule": None}
    assert _standing(client, first).status_code == 422  # nothing to reuse yet
    _save(client, first, "Sample Loan", "Loans")
    assert _standing(client, first).json() == {"changed": 1}
    assert _seen(db, earlier) == [("Sample Loan", "Loans")] and not earlier.needs_review
    assert _seen(db, *others) == before
    assert _standing(client, others[2]).status_code == 422

    new = _txn(db, 9000, 12)
    apply_categorization_to_transaction(db, new)
    db.commit()
    assert _seen(db, new) == [("Sample Loan", "Loans")] and not new.needs_review
    categorize_all_transactions(db)
    assert _seen(db, new, *others[:1]) == [("Sample Loan", "Loans"), (None, "Uncategorized")]

    _standing(client, first, on=False)
    later = _txn(db, 9000, 12)
    apply_categorization_to_transaction(db, later)
    assert _seen(db, later, new) == [(None, "Uncategorized"), ("Sample Loan", "Loans")]


def test_choices_made_by_hand_or_by_an_account_rule_stay(client, db):
    first = _txn(db, 9000, 12)
    sorted_one = _txn(db, 9000, category="Gifts", source="user")
    shared = _txn(db, 9000, category="Self Transfer", source="account_rule")
    named = _txn(db, 9000)
    client.put(f"/api/v1/transactions/{named.id}/details", json={"name": "Other"})
    _save(client, first, "Sample Loan", "Loans")
    _standing(client, first)
    assert _seen(db, sorted_one, shared, named) == [
        ("Sample Loan", "Gifts"), ("Sample Loan", "Self Transfer"), ("Other", "Loans")]
    # A new name replaces the one it gave, and no other
    _save(client, first, "Home Loan", "Loans")
    _standing(client, first)
    assert [n for n, _ in _seen(db, sorted_one, named)] == ["Home Loan", "Other"]


def test_set_aside_is_left_to_its_own_rule(client, db):
    first, second = _txn(db, 10000, 11), _txn(db, 10000, 12)
    _save(client, first, "Giving", "Set aside")
    _standing(client, first)
    assert _seen(db, second) == [("Giving", "Uncategorized")]
