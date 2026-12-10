"""Milestone 7: three-way reconciliation with an exceptions queue, and the returns dashboard.

Sandboxes and test data only.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pytest

from conftest import fund
from ledgergate import payments, reconcile
from ledgergate.payments import Actor
from ledgergate.rails import metrics, plaid
from ledgergate.rails.simbank import Outcome, SimBank

ALICE = Actor("user:alice", "alice")
AGENT = Actor("agent:assistant", "alice")
OPS = Actor("approver:ops1")
BANK = Actor("system:bank")
ACCESS = "access-sandbox-fake"


def _submitted(conn, amount):
    p = payments.propose(conn, AGENT, payee="acme-electric", amount_cents=amount)
    payments.consent(conn, ALICE, p["id"], granted_via="api")
    payments.approve(conn, OPS, p["id"], cancel_window_s=0)
    payments.submit_due(conn, now=datetime.now(timezone.utc) + timedelta(seconds=1))
    return payments.get(conn, p["id"])


def _with_plaid(conn, fake, amount, *, provider_amount=None):
    """A submitted payment whose rail_ref is a (fake) Plaid transfer id."""
    p = _submitted(conn, amount)
    cents = provider_amount if provider_amount is not None else amount
    auth = fake.authorization_create(access_token=ACCESS, account_id="acc-1", type="debit",
                                     amount=f"{cents // 100}.{cents % 100:02d}", legal_name="Test User")
    tr = fake.transfer_create(access_token=ACCESS, account_id="acc-1",
                              authorization_id=auth["authorization"]["id"], description="billpay")["transfer"]
    payments.set_rail(conn, p["id"], "plaid_ach", tr["id"])
    return p["id"], tr["id"]


def _seed_month(conn):
    """A clean month (14 payments incl. one clean return) plus exactly 5 breaks of different types."""
    fund(conn, "alice", 1_000_000)
    fake = plaid.FakePlaid()
    now = datetime.now(timezone.utc)
    clean = [_with_plaid(conn, fake, 1000 + 137 * i) for i in range(13)]
    clean_return = _with_plaid(conn, fake, 4200)
    dup = _with_plaid(conn, fake, 5100)
    amount_off = _with_plaid(conn, fake, 5200, provider_amount=5250)
    status_off = _with_plaid(conn, fake, 5300)
    conn.commit()

    bank = SimBank(conn, scenario={clean_return[0]: Outcome("R02", after_settlement=True)})
    bank.run_cycle(now)
    bank.run_cycle(now + timedelta(minutes=1))  # delivers the after-settlement return
    conn.commit()

    for _, tid in clean + [dup, amount_off]:
        fake.sandbox_transfer_simulate(tid, "posted")
        fake.sandbox_transfer_simulate(tid, "settled")
    fake.sandbox_transfer_simulate(clean_return[1], "posted")
    fake.sandbox_transfer_simulate(clean_return[1], "settled")
    fake.sandbox_transfer_simulate(clean_return[1], "returned", ach_return_code="R02")

    # Break: duplicate. The provider reports the same transfer settled twice.
    fake.sandbox_transfer_simulate(dup[1], "settled")
    # Break: status_mismatch. The provider says returned; the bank file and the ledger say settled.
    fake.sandbox_transfer_simulate(status_off[1], "posted")
    fake.sandbox_transfer_simulate(status_off[1], "returned", ach_return_code="R01")
    # Break: missing_in_ledger. A transfer exists at the provider with no ledger payment.
    auth = fake.authorization_create(access_token=ACCESS, account_id="acc-1", type="debit",
                                     amount="77.00", legal_name="Test User")
    ghost = fake.transfer_create(access_token=ACCESS, account_id="acc-1",
                                 authorization_id=auth["authorization"]["id"], description="ghost")["transfer"]
    fake.sandbox_transfer_simulate(ghost["id"], "settled")
    # Break: missing_in_bank. Settled in the ledger by hand; no bank file ever carried it.
    manual = _with_plaid(conn, fake, 5400)
    payments.settle(conn, BANK, manual[0])
    fake.sandbox_transfer_simulate(manual[1], "settled")
    conn.commit()
    plaid.sync_to_db(conn, fake)
    conn.commit()
    expected = {
        (dup[1], "duplicate"),
        (amount_off[1], "amount_mismatch"),
        (status_off[1], "status_mismatch"),
        (ghost["id"], "missing_in_ledger"),
        (manual[1], "missing_in_bank"),
    }
    return expected, clean, clean_return


def _exceptions(conn):
    return {(r["rail_ref"], r["type"]) for r in conn.execute("SELECT rail_ref, type FROM recon_exceptions")}


def test_three_way_recon_finds_exactly_the_seeded_breaks(conn):
    expected, clean, clean_return = _seed_month(conn)
    assert payments.get(conn, clean_return[0])["state"] == "returned"
    assert all(payments.get(conn, pid)["state"] == "settled" for pid, _ in clean)

    first = reconcile.run(conn)
    conn.commit()
    assert first["found"] == 5 and first["new"] == 5
    assert _exceptions(conn) == expected  # 5 found, 0 false alarms

    second = reconcile.run(conn)
    conn.commit()
    assert second["found"] == 5 and second["new"] == 0
    assert conn.execute("SELECT count(*) AS n FROM recon_exceptions").fetchone()["n"] == 5
    assert conn.execute("SELECT count(*) AS n FROM recon_runs").fetchone()["n"] == 2


def test_clean_month_has_no_exceptions(conn):
    fund(conn, "alice", 100_000)
    fake = plaid.FakePlaid()
    ids = [_with_plaid(conn, fake, 1500 + i) for i in range(5)]
    conn.commit()
    SimBank(conn, scenario={}).run_cycle(datetime.now(timezone.utc))
    for _, tid in ids:
        fake.sandbox_transfer_simulate(tid, "posted")
        fake.sandbox_transfer_simulate(tid, "settled")
    plaid.sync_to_db(conn, fake)
    conn.commit()
    assert reconcile.run(conn) == {"run_id": 1, "found": 0, "new": 0}


def test_missing_in_provider(conn):
    fund(conn, "alice", 10_000)
    p = _submitted(conn, 3000)
    conn.commit()
    SimBank(conn, scenario={}).run_cycle(datetime.now(timezone.utc))
    conn.commit()
    reconcile.run(conn)
    rail_ref = payments.get(conn, p["id"])["rail_ref"]
    assert _exceptions(conn) == {(rail_ref, "missing_in_provider")}


# ---- Returns dashboard --------------------------------------------------------------------

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def _seed_returns(conn, counts: dict[str, int], entries: int = 1000):
    """Forward debit entries and returns straight into the bank tables (test data only)."""
    f = conn.execute("""INSERT INTO bank_files (direction, kind, body, created_at)
                        VALUES ('outbound', 'origination', 'seed', %s) RETURNING id""", (NOW,)).fetchone()["id"]
    for i in range(entries):
        conn.execute("""INSERT INTO bank_records (file_id, kind, rail_ref, trace_number, transaction_code,
                                                  amount_cents, presentment, recorded_at)
                        VALUES (%s, 'entry', %s, %s, '27', 1000, 1, %s)""",
                     (f, f"SEED-{i}", f"12104288{i:07d}", NOW - timedelta(days=1 + i % 50)))
    n = 0
    for code, k in counts.items():
        for _ in range(k):
            conn.execute("""INSERT INTO bank_records (file_id, kind, rail_ref, trace_number, original_trace,
                                                      transaction_code, amount_cents, return_code, recorded_at)
                            VALUES (%s, 'return', %s, %s, %s, '26', 1000, %s, %s)""",
                         (f, f"SEED-{n}", f"23138010{n:07d}", f"12104288{n:07d}", code,
                          NOW - timedelta(days=2)))
            n += 1
    # Outside the 60-day window: must not count.
    conn.execute("""INSERT INTO bank_records (file_id, kind, rail_ref, trace_number, transaction_code,
                                              amount_cents, presentment, recorded_at)
                    VALUES (%s, 'entry', 'OLD-1', '121042889999999', '27', 1000, 1, %s)""",
                 (f, NOW - timedelta(days=90)))
    conn.execute("""INSERT INTO bank_records (file_id, kind, rail_ref, trace_number, original_trace,
                                              transaction_code, amount_cents, return_code, recorded_at)
                    VALUES (%s, 'return', 'OLD-1', '231380109999999', '121042889999999', '26', 1000, 'R10', %s)""",
                 (f, NOW - timedelta(days=90)))
    conn.commit()


def test_returns_dashboard_over_unauthorized_threshold(conn):
    _seed_returns(conn, {"R10": 3, "R05": 1, "R07": 1, "R29": 2, "R02": 5, "R03": 2, "R01": 20})
    m = metrics.return_rates(conn, now=NOW)
    assert m["window_days"] == 60 and m["debit_entries"] == 1000
    u, a, o = m["unauthorized"], m["administrative"], m["overall"]
    assert (u["count"], u["rate"], u["threshold"], u["over_threshold"]) == (7, 0.007, 0.005, True)
    assert (a["count"], a["rate"], a["threshold"], a["over_threshold"]) == (7, 0.007, 0.03, False)
    assert (o["count"], o["rate"], o["threshold"], o["over_threshold"]) == (34, 0.034, 0.15, False)
    assert u["by_code"] == {"R05": 1, "R07": 1, "R10": 3, "R29": 2}


def test_returns_dashboard_under_threshold(conn):
    _seed_returns(conn, {"R10": 2, "R29": 2})
    u = metrics.return_rates(conn, now=NOW)["unauthorized"]
    assert (u["count"], u["rate"], u["over_threshold"]) == (4, 0.004, False)


def test_returns_dashboard_with_no_entries(conn):
    m = metrics.return_rates(conn, now=NOW)
    assert m["debit_entries"] == 0 and m["unauthorized"]["rate"] == 0.0
    assert m["unauthorized"]["over_threshold"] is False


@pytest.mark.parametrize("token,status", [("tok-ops", 200), ("tok-system", 200), ("tok-alice", 403),
                                          ("tok-agent", 403), ("nope", 401)])
def test_rails_routes_are_for_approvers_and_systems_only(live_api, token, status):
    h = {"Authorization": f"Bearer {token}"}
    r1 = httpx.get(live_api + "/metrics/returns", headers=h)
    r2 = httpx.get(live_api + "/recon/exceptions", headers=h)
    assert (r1.status_code, r2.status_code) == (status, status)
    if status == 200:
        assert r1.json()["unauthorized"]["threshold"] == 0.005
        assert r2.json() == {"exceptions": []}
