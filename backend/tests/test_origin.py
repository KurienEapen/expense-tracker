"""Other websites open in the same browser must not reach Passbook (app/core/origin.py)."""
import json
import re
import time
from datetime import datetime

import pytest
from fastapi.routing import APIRoute
from sqlalchemy import event
from starlette.requests import Request
from starlette.routing import Mount

from app.core.config import Settings, settings
from app.core.origin import _PRIVATE, SAFETY_HEADERS, refusal
from app.core.security import calculate_hmac_signature, compute_idempotency_key
from app.main import app
from app.models.passthrough import PassItem
from app.models.raw_message import RawMessage
from app.models.transaction import Transaction

HOME = "127.0.0.1:8000"
OWN = {"Host": HOME, "Origin": f"http://{HOME}", "Sec-Fetch-Site": "same-origin",
       "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"}
LINK = {"Host": HOME, "Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}
FRAME = {**LINK, "Sec-Fetch-Dest": "iframe"}
FETCH = {"Host": HOME, "Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Dest": "empty"}


def _payment(db, category="Uncategorized"):
    txn = Transaction(source="sms", issuer="HDFC", card_type="account", transaction_type="debit",
                      amount_paise=50000, merchant_clean="Asha Sample", category=category, status="settled",
                      transacted_at_utc=datetime.utcnow())
    db.add(txn)
    db.commit()
    return txn


def _request(host_headers, scheme="http", method="POST", **headers):
    pairs = [(b"host", h.encode()) for h in host_headers]
    pairs += [(k.replace("_", "-").encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "method": method, "scheme": scheme, "path": "/api/v1/budgets", "headers": pairs})


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.1:8000", "localhost:8021", "LocalHost", "[::1]:8000", "[::1]"])
def test_passbook_answers_to_its_own_addresses(client, host):
    assert client.get("/", headers={"Host": host}).status_code == 200
    assert client.get("/api/v1/health", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("host", [
    "evil.example", "evil.example:8000", "localhost.evil.example", "127.0.0.1.evil.example", "evil-localhost",
    "localhost.", "user@localhost", "localhost:80:80", "localhost:", "localhost:x", "::1", "[::1", "0.0.0.0:8000", "",
])
def test_any_other_address_is_refused_everywhere(client, db, host):
    """A web address pointed at this computer (DNS rebinding) looks same-origin to the browser."""
    txn = _payment(db)
    headers = {**OWN, "Host": host, "Origin": f"http://{host}"}
    for path in ("/", "/app.js", "/docs", "/openapi.json", "/api/v1/transactions"):
        assert client.get(path, headers=headers).status_code == 400, path
    res = client.post(f"/api/v1/categories/{txn.id}/dismiss-non-transactional", headers=headers)
    assert res.status_code == 400 and res.json() == {"detail": "Passbook does not answer to this address"}
    db.refresh(txn)
    assert txn.status == "settled"


def test_a_missing_or_doubled_host_is_refused():
    assert refusal(_request([]))[0] == 400
    assert refusal(_request([HOME, "evil.example"]))[0] == 400
    assert refusal(_request([HOME])) is None


@pytest.mark.parametrize("headers", [
    {"Origin": "https://evil.example"},
    {"Origin": "null"},
    {"Origin": ""},
    {"Origin": "http://127.0.0.1:8024"},     # another port
    {"Origin": "http://localhost:8000"},     # another name for this computer
    {"Origin": "https://127.0.0.1:8000"},    # another scheme
    {"Origin": "http://127.0.0.1:8000.evil.example"},
    {"Sec-Fetch-Site": "cross-site"},
    {"Sec-Fetch-Site": "same-site"},
    {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"},  # a posted form
    {"Sec-Fetch-Site": "cross-site", "Origin": "http://127.0.0.1:8000"},
])
def test_another_website_cannot_change_anything(client, db, headers):
    txn = _payment(db)
    headers = {"Host": HOME, **headers}
    for res in (
        client.post(f"/api/v1/categories/{txn.id}/dismiss-non-transactional", headers=headers),
        client.put(f"/api/v1/transactions/{txn.id}/notes", json={"notes": "changed"}, headers=headers),
        client.delete(f"/api/v1/transactions/{txn.id}/tags/1", headers=headers),
        client.post("/api/v1/statement/import", headers=headers, data={"account": "HDFC", "rows": "[]"},
                    files={"file": ("s.csv", b"Date,Narration,Debit,Credit\n01/12/2026,SAMPLE SHOP,99.00,", "text/csv")}),
    ):
        assert res.status_code == 403
        assert res.json() == {"detail": "Passbook does not accept this from another website"}
    db.refresh(txn)
    assert (txn.status, txn.notes) == ("settled", None)
    assert db.query(RawMessage).count() == 0 and db.query(Transaction).count() == 1


@pytest.mark.parametrize("headers", [
    OWN,
    {**OWN, "Host": "localhost:8021", "Origin": "http://localhost:8021"},
    {"Host": HOME, "Origin": f"http://{HOME}"},  # an older browser
    {"Host": HOME},                              # the phone app, curl
])
def test_passbooks_own_pages_and_other_programs_can_save(client, db, headers):
    txn = _payment(db)
    assert client.post(f"/api/v1/transactions/{txn.id}/notes", json={"notes": "mine"}, headers=headers).status_code == 200
    db.refresh(txn)
    assert txn.notes == "mine"


def test_the_public_name_works_behind_nginx_only_when_listed(monkeypatch):
    """nginx passes the name on and ends HTTPS, so the app may see http where the browser says https."""
    name, https = ["expense.example.com"], "https://expense.example.com"
    assert Settings.model_fields["ALLOWED_HOSTS"].default == ""
    assert refusal(_request(name, origin=https))[0] == 400

    monkeypatch.setattr(settings, "ALLOWED_HOSTS", "other.example, Expense.Example.com")
    for scheme in ("http", "https"):
        assert refusal(_request(name, scheme, origin=https, sec_fetch_site="same-origin")) is None
        assert refusal(_request(name, scheme, origin="https://evil.example"))[0] == 403
    assert refusal(_request(name, "https", origin="http://expense.example.com"))[0] == 403
    assert refusal(_request(["www.expense.example.com"]))[0] == 400
    # A listed name does not loosen the local ones, whatever scheme a header claims
    assert refusal(_request([HOME], "https", origin=f"https://{HOME}"))[0] == 403


@pytest.mark.parametrize("path", ["/api/v1/transactions", "/api/v1/transactions/export/csv", "/docs", "/redoc", "/openapi.json"])
def test_another_website_can_link_here_but_not_read(client, path):
    for headers in (FETCH, FRAME, {**FETCH, "Sec-Fetch-Site": "same-site"},
                    {**FETCH, "Sec-Fetch-Mode": "cors", "Origin": "https://evil.example"},
                    {"Host": HOME, "Origin": "https://evil.example"}):
        assert client.get(path, headers=headers).status_code == 403
        assert client.head(path, headers=headers).status_code == 403
    for headers in (LINK, {**LINK, "Sec-Fetch-Site": "none"}, OWN, {"Host": HOME}):
        assert client.get(path, headers=headers).status_code == 200
    assert client.get("/", headers=LINK).status_code == 200


def test_every_route_is_covered():
    """A new route outside these paths would be readable from another website."""
    for route in app.routes:
        assert route.path.startswith(_PRIVATE) or (isinstance(route, Mount) and route.name == "static"), route.path


def test_a_link_cannot_update_the_pass_through_list(client, db):
    _payment(db, "Pass-through")
    # As a link, with a line break that routes ignore, and as an address typed in that redirects
    for path, headers in (("", LINK), ("%0A", LINK), ("", {**LINK, "Sec-Fetch-Site": "none"})):
        assert client.get(f"/api/v1/pass-through{path}", headers=headers).status_code in (404, 405)
    assert client.post("/api/v1/pass-through", headers=LINK).status_code == 403
    assert db.query(PassItem).count() == 0
    assert client.post("/api/v1/pass-through", headers={**OWN, "Origin": f"http://{HOME}"}).json()["waiting_inr"] == 500
    assert db.query(PassItem).count() == 1


def test_no_get_writes(client, db, engine):
    """Anyone can link to a GET, so one that writes could be set off from another website."""
    _payment(db, "Pass-through")
    writes, wrote = [], set()

    def note(conn, cursor, statement, *_):
        if re.match(r"\s*(insert|update|delete|replace)\b", statement, re.I):
            writes.append(statement)

    event.listen(engine, "before_cursor_execute", note)
    try:
        for route in app.routes:
            if isinstance(route, APIRoute) and "GET" in route.methods:
                writes.clear()
                client.get(re.sub(r"\{\w+\}", "1", route.path), params={"name": "Asha Sample"})
                if writes:
                    wrote.add(route.path)
    finally:
        event.remove(engine, "before_cursor_execute", note)
    assert wrote == set()


def test_the_phone_can_still_send_signed_messages(client, db):
    now = int(time.time())
    sender, text = "HDFCBK", "Rs 1,250.00 spent on HDFC Bank Card x1234 at SAMPLE CAFE on 29-12-2026."
    raw = json.dumps({
        "idempotency_key": compute_idempotency_key(sender, text, now * 1000), "source": "sms", "sender": sender,
        "body": text, "received_at_ms": now * 1000, "device_tz": "Asia/Kolkata"}).encode()
    okhttp = {
        "X-Device-Id": settings.BOOTSTRAP_DEVICE_ID, "X-Timestamp": str(now),
        "X-Signature": calculate_hmac_signature(settings.BOOTSTRAP_DEVICE_SECRET, str(now), raw),
        "Content-Type": "application/json", "Host": HOME, "Connection": "Keep-Alive",
        "Accept-Encoding": "gzip", "User-Agent": "okhttp/4.12.0"}
    assert client.post("/api/v1/ingest", content=raw, headers={**okhttp, "Origin": "https://evil.example"}).status_code == 403
    assert db.query(RawMessage).count() == 0
    assert client.post("/api/v1/ingest", content=raw, headers=okhttp).json()["status"] == "stored"
    assert db.query(RawMessage).count() == 1


def test_downloads_and_uploads_still_work(client, db):
    _payment(db)
    saved = client.get("/api/v1/transactions/export/csv", headers={**LINK, "Sec-Fetch-Site": "same-origin"})
    assert "Asha Sample" in saved.text and "attachment" in saved.headers["content-disposition"]
    account = client.get("/api/v1/statement/accounts", headers=OWN).json()[0]["value"]
    sent = client.post("/api/v1/statement/preview", headers=OWN, data={"account": account},
                       files={"file": ("s.csv", b"Date,Narration,Debit,Credit\n01/12/2026,SAMPLE SHOP,99.00,", "text/csv")})
    assert sent.status_code == 200 and sent.json()["counts"]["new"] == 1


def test_every_answer_says_not_to_frame_it(client):
    for path, headers in (("/", OWN), ("/app.js", OWN), ("/docs", OWN), ("/api/v1/transactions/export/csv", OWN),
                          ("/no-such-page", OWN), ("/api/v1/transactions", FETCH), ("/", {"Host": "evil.example"})):
        answer = client.get(path, headers=headers).headers
        assert {name: answer.get(name) for name in SAFETY_HEADERS} == SAFETY_HEADERS, path
    assert SAFETY_HEADERS == {"X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
                              "Referrer-Policy": "same-origin"}


def test_headers_a_proxy_adds_are_not_trusted_and_every_origin_must_match():
    assert refusal(_request(["evil.example"], x_forwarded_host=HOME, x_forwarded_proto="http"))[0] == 400
    request = _request([HOME])
    request.scope["headers"] += [(b"origin", b"http://" + HOME.encode()), (b"origin", b"https://evil.example")]
    request.scope["method"] = "POST"
    assert refusal(request)[0] == 403
