"""Milestone 8: card disputes from Stripe test-mode webhooks."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from ledgergate import audit, ledger

SECRET = "whsec_test_secret_for_unit_tests"
FEE = 1500


def sign(payload: bytes, secret: str = SECRET, ts: int | None = None) -> str:
    """Stripe-Signature: t=<ts>,v1=HMAC_SHA256(secret, f'{ts}.{payload}')."""
    ts = int(time.time()) if ts is None else ts
    mac = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


def evt(event_id: str, etype: str, obj: dict) -> dict:
    return {"id": event_id, "object": "event", "type": etype, "api_version": "2024-06-20",
            "data": {"object": obj}}


def charge_evt(event_id="evt_c1", charge="ch_1", user="alice", amount=5000):
    return evt(event_id, "charge.succeeded",
               {"id": charge, "object": "charge", "amount": amount, "currency": "usd",
                "metadata": {"user_ref": user}})


def dispute_obj(status: str, dispute="dp_1", charge="ch_1", amount=5000):
    return {"id": dispute, "object": "dispute", "charge": charge, "amount": amount, "currency": "usd",
            "status": status, "balance_transactions": [{"fee": FEE}]}


def created_evt(event_id="evt_d1", **kw):
    return evt(event_id, "charge.dispute.created", dispute_obj("needs_response", **kw))


def closed_evt(status: str, event_id="evt_d2", **kw):
    return evt(event_id, "charge.dispute.closed", dispute_obj(status, **kw))


@pytest.fixture
def client(fresh_db, tokens, monkeypatch):
    from ledgergate import db
    from ledgergate.api import create_app

    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", SECRET)
    with TestClient(create_app()) as c:
        yield c
    db.close_pool()


def post(client, event: dict, *, secret: str = SECRET, header: str | None = None):
    body = json.dumps(event).encode()
    return client.post("/webhooks/stripe", content=body,
                       headers={"Stripe-Signature": header or sign(body, secret),
                                "Content-Type": "application/json"})


def bal(conn, code):
    return ledger.balance(conn, code)["posted"]


def counts(conn):
    return {t: conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"]
            for t in ("transfers", "audit_log", "outbox", "stripe_events")}


def test_won_dispute_returns_to_zero_holding(client, conn):
    assert post(client, charge_evt()).status_code == 200
    assert post(client, created_evt()).status_code == 200
    conn.commit()
    assert bal(conn, "disputes:holding") == 5000
    assert post(client, closed_evt("won")).status_code == 200
    conn.commit()
    assert bal(conn, "disputes:holding") == 0
    assert bal(conn, "user:alice:wallet") == 5000
    assert bal(conn, "disputes:losses") == 0
    assert bal(conn, "disputes:fees") == FEE
    assert bal(conn, "stripe:receivable") == 5000 - FEE
    assert ledger.net_of_all_balances(conn) == 0
    assert audit.verify(conn) == (True, None)
    topics = conn.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"]
    assert topics >= 3


def test_lost_dispute_writes_off_to_losses(client, conn):
    post(client, charge_evt())
    post(client, created_evt())
    assert post(client, closed_evt("lost")).status_code == 200
    conn.commit()
    assert bal(conn, "disputes:holding") == 0
    assert bal(conn, "disputes:losses") == 5000
    assert bal(conn, "disputes:fees") == FEE
    assert bal(conn, "user:alice:wallet") == 5000
    assert bal(conn, "stripe:receivable") == 0 - FEE
    assert ledger.net_of_all_balances(conn) == 0


def test_replayed_event_applies_once(client, conn):
    post(client, charge_evt())
    r1 = post(client, created_evt())
    conn.commit()
    before = counts(conn)
    r2 = post(client, created_evt())
    conn.commit()
    assert r1.status_code == r2.status_code == 200
    assert r2.json()["result"] == "duplicate"
    assert counts(conn) == before
    assert bal(conn, "disputes:holding") == 5000


def test_bad_signature_is_400_and_changes_nothing(client, conn):
    post(client, charge_evt())
    conn.commit()
    before = counts(conn)
    assert post(client, created_evt(), secret="whsec_wrong").status_code == 400
    assert post(client, created_evt(), header="garbage").status_code == 400
    body = json.dumps(created_evt()).encode()
    assert client.post("/webhooks/stripe", content=body).status_code == 400
    old = sign(body, ts=int(time.time()) - 3600)
    assert post(client, created_evt(), header=old).status_code == 400
    conn.commit()
    assert counts(conn) == before


def test_closed_before_created_is_refused_and_retryable(client, conn):
    post(client, charge_evt())
    r = post(client, closed_evt("won"))
    assert r.status_code == 409
    conn.commit()
    assert conn.execute("SELECT count(*) AS n FROM stripe_events WHERE event_id='evt_d2'").fetchone()["n"] == 0


@pytest.mark.sandbox
def test_live_test_mode_dispute_card_creates_dispute():
    key = os.environ.get("STRIPE_SECRET_KEY")
    if not key:
        pytest.skip("STRIPE_SECRET_KEY not set")
    if not key.startswith("sk_test_"):
        pytest.fail("refusing to use a key that is not a Stripe test key")
    import stripe

    c = stripe.StripeClient(key)
    pi = c.v1.payment_intents.create(params={
        "amount": 5000, "currency": "usd", "payment_method": "pm_card_createDispute",
        "confirm": True, "automatic_payment_methods": {"enabled": True, "allow_redirects": "never"},
    })
    assert pi.status == "succeeded"
    found = []
    for _ in range(30):
        found = list(c.v1.disputes.list(params={"payment_intent": pi.id}).data)
        if found:
            break
        time.sleep(2)
    assert found, "no dispute appeared for the dispute test card"
    assert found[0].amount == 5000
