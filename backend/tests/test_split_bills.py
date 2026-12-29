from datetime import datetime
from app.models.transaction import Transaction

def _seed(db, transaction_type="debit", amount_paise=19700, category="Food & Dining", merchant="Swiggy"):
    txn = Transaction(
        source="sms",
        issuer="HDFC",
        card_type="credit",
        transaction_type=transaction_type,
        amount_paise=amount_paise,
        currency="INR",
        merchant_raw=merchant,
        merchant_clean=merchant,
        category=category,
        transacted_at_utc=datetime.utcnow(),
        status="settled"
    )
    db.add(txn)
    db.commit()
    db.refresh(txn)
    return txn

def test_split_and_unsplit_transaction(client, db):
    _seed(db)
    # 1. Fetch transactions list
    txns_res = client.get("/api/v1/transactions")
    assert txns_res.status_code == 200
    txns = txns_res.json()
    assert len(txns) > 0

    target_txn = next(t for t in txns if t["transaction_type"] == "debit")
    txn_id = target_txn["id"]
    total_inr = target_txn["amount_inr"]
    half_share = round(total_inr / 2.0, 2)

    # 2. Split Bill with 1/2 ratio preset
    split_res = client.post(f"/api/v1/transactions/{txn_id}/split", json={
        "my_share_inr": half_share,
        "ratio_label": "1/2"
    })
    assert split_res.status_code == 200
    data = split_res.json()
    assert data["is_split"] is True
    assert data["my_share_inr"] == half_share
    assert data["reimbursable_inr"] == round(total_inr - half_share, 2)
    assert data["split_ratio_label"] == "1/2"

    # 3. Check summary stats reflects net personal spend & net receivables
    stats_res = client.get("/api/v1/transactions/stats/summary")
    assert stats_res.status_code == 200
    stats_data = stats_res.json()
    assert "net_receivables_inr" in stats_data
    assert stats_data["net_receivables_inr"] >= round(total_inr - half_share, 2)

    # 4. Unsplit transaction
    unsplit_res = client.post(f"/api/v1/transactions/{txn_id}/unsplit")
    assert unsplit_res.status_code == 200
    unsplit_data = unsplit_res.json()
    assert unsplit_data["is_split"] is False
    assert unsplit_data["reimbursable_inr"] == 0.0

def test_mark_and_dismiss_repayment(client, db):
    txn_id = _seed(db, transaction_type="credit", category="Transfers", merchant="Sample Person").id

    # 1. Mark as repayment
    rep_res = client.post(f"/api/v1/transactions/{txn_id}/repayment")
    assert rep_res.status_code == 200
    rep_data = rep_res.json()
    assert rep_data["category"] == "Repayments"
    assert rep_data["is_repayment_candidate"] is False

    # 2. Dismiss repayment
    dis_res = client.post(f"/api/v1/transactions/{txn_id}/dismiss_repayment")
    assert dis_res.status_code == 200
    assert dis_res.json()["needs_review"] is False

def test_transaction_dev_notes(client, db):
    _seed(db)
    txns = client.get("/api/v1/transactions").json()
    assert len(txns) > 0
    txn_id = txns[0]["id"]

    # 1. Update notes
    res = client.post(f"/api/v1/transactions/{txn_id}/notes", json={"notes": "Test developer classification feedback"})
    assert res.status_code == 200
    assert res.json()["notes"] == "Test developer classification feedback"

    # 2. Query debug notes
    debug_res = client.get("/api/v1/transactions/debug/notes")
    assert debug_res.status_code == 200
    notes_list = debug_res.json()
    assert any(t["id"] == txn_id for t in notes_list)

    # 3. Clear notes
    clear_res = client.post(f"/api/v1/transactions/{txn_id}/notes", json={"notes": ""})
    assert clear_res.status_code == 200
    assert clear_res.json()["notes"] is None
