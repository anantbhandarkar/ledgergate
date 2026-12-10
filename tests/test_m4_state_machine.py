"""Milestone 4 (part 1): the payment state machine, consent, cancel window, audit chain."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from conftest import fund
from ledgergate import audit, ledger, payments
from ledgergate.payments import Actor, PaymentError

ALICE = Actor("user:alice", "alice")
AGENT = Actor("agent:assistant", "alice")
OPS = Actor("approver:ops1")
BANK = Actor("system:bank")


def _to_pending(conn, amount=2500, window=60):
    p = payments.propose(conn, AGENT, payee="acme-electric", amount_cents=amount)
    payments.consent(conn, ALICE, p["id"], granted_via="api")
    p = payments.approve(conn, OPS, p["id"], cancel_window_s=window)
    conn.commit()
    return p


def test_happy_path_holds_then_settles(conn):
    fund(conn, "alice", 10_000)
    p = _to_pending(conn)
    assert p["state"] == "pending"
    assert ledger.balance(conn, "user:alice:wallet") == {"posted": 10_000, "pending": -2500}

    later = datetime.now(timezone.utc) + timedelta(seconds=61)
    submitted = payments.submit_due(conn, now=later)
    assert [s["id"] for s in submitted] == [p["id"]]
    payments.settle(conn, BANK, p["id"])
    conn.commit()
    assert payments.get(conn, p["id"])["state"] == "settled"
    assert ledger.balance(conn, "user:alice:wallet") == {"posted": 7500, "pending": 0}
    states = [r["to_state"] for r in conn.execute(
        "SELECT to_state FROM payment_events WHERE payment_id=%s ORDER BY id", (p["id"],))]
    assert states == ["proposed", "consented", "approved", "pending", "submitted", "settled"]


def test_nothing_submits_inside_the_cancel_window(conn):
    fund(conn, "alice", 10_000)
    _to_pending(conn, window=600)
    assert payments.submit_due(conn, now=datetime.now(timezone.utc)) == []


def test_cancel_in_window_voids_the_hold(conn):
    fund(conn, "alice", 10_000)
    p = _to_pending(conn)
    payments.cancel(conn, ALICE, p["id"])
    conn.commit()
    assert payments.get(conn, p["id"])["state"] == "canceled"
    assert ledger.balance(conn, "user:alice:wallet") == {"posted": 10_000, "pending": 0}


def test_cancel_after_submit_is_refused(conn):
    fund(conn, "alice", 10_000)
    p = _to_pending(conn, window=0)
    payments.submit_due(conn, now=datetime.now(timezone.utc) + timedelta(seconds=1))
    conn.commit()
    with pytest.raises(PaymentError, match="cannot cancel"):
        payments.cancel(conn, ALICE, p["id"])


def test_after_settlement_only_a_reversing_entry_undoes_it(conn):
    fund(conn, "alice", 10_000)
    p = _to_pending(conn, window=0)
    payments.submit_due(conn, now=datetime.now(timezone.utc) + timedelta(seconds=1))
    payments.settle(conn, BANK, p["id"])
    payments.reverse(conn, OPS, p["id"], reason="biller refund")
    conn.commit()
    assert payments.get(conn, p["id"])["state"] == "reversed"
    assert ledger.balance(conn, "user:alice:wallet")["posted"] == 10_000
    assert conn.execute("SELECT count(*) AS n FROM transfers WHERE kind='reversal'").fetchone()["n"] == 1


@pytest.mark.parametrize("actor", [AGENT, Actor("system:scheduler")])
def test_agents_and_systems_cannot_approve(conn, actor):
    fund(conn, "alice", 10_000)
    p = payments.propose(conn, AGENT, payee="acme-electric", amount_cents=100)
    payments.consent(conn, ALICE, p["id"], granted_via="api")
    with pytest.raises(PaymentError, match="approve"):
        payments.approve(conn, actor, p["id"], cancel_window_s=60)


def test_approval_needs_consent_first(conn):
    fund(conn, "alice", 10_000)
    p = payments.propose(conn, AGENT, payee="acme-electric", amount_cents=100)
    with pytest.raises(PaymentError):
        payments.approve(conn, OPS, p["id"], cancel_window_s=60)


def test_only_the_owner_can_consent(conn):
    p = payments.propose(conn, AGENT, payee="acme-electric", amount_cents=100)
    for who in (AGENT, OPS, Actor("user:bob", "bob")):
        with pytest.raises(PaymentError, match="consent"):
            payments.consent(conn, who, p["id"], granted_via="api")


def test_revoking_consent_cancels_pending_payments_and_voids_holds(conn):
    fund(conn, "alice", 10_000)
    p = _to_pending(conn)
    payments.revoke_consent(conn, ALICE, payments.get(conn, p["id"])["consent_id"])
    conn.commit()
    assert payments.get(conn, p["id"])["state"] == "canceled"
    assert ledger.balance(conn, "user:alice:wallet")["pending"] == 0


def test_approval_fails_on_insufficient_available_balance(conn):
    fund(conn, "alice", 1000)
    p = payments.propose(conn, AGENT, payee="acme-electric", amount_cents=5000)
    payments.consent(conn, ALICE, p["id"], granted_via="api")
    with pytest.raises(PaymentError, match="insufficient"):
        payments.approve(conn, OPS, p["id"], cancel_window_s=60)


def test_every_transition_writes_an_outbox_event_in_the_same_transaction(conn):
    fund(conn, "alice", 10_000)
    p = _to_pending(conn)
    topics = [r["payload"]["to_state"] for r in conn.execute(
        "SELECT payload FROM outbox WHERE key=%s ORDER BY id", (str(p["id"]),))]
    assert topics == ["proposed", "consented", "approved", "pending"]


def test_audit_chain_verifies_and_detects_tampering(conn, fresh_db):
    fund(conn, "alice", 10_000)
    _to_pending(conn)
    assert audit.verify(conn) == (True, None)
    with psycopg.connect(fresh_db, autocommit=True) as admin:
        admin.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_append_only")
        admin.execute("UPDATE audit_log SET data = '{\"amount_cents\": 1}' WHERE seq = 2")
    ok, bad_seq = audit.verify(conn)
    assert ok is False and bad_seq == 2


def test_api_and_mcp_server_use_one_cancel_window(monkeypatch):
    from ledgergate import mcp_server

    monkeypatch.setenv("LEDGERGATE_CANCEL_WINDOW_S", "123")
    assert payments.cancel_window_s() == mcp_server.cancel_window_s() == 123
