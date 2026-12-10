"""Milestones 5-6: rails, settlement files, ACH returns and the retry policy.

Sandboxes and test data only. Routing numbers are public test numbers, account numbers are fictitious.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from conftest import fund
from ledgergate import ledger, payments
from ledgergate.payments import Actor
from ledgergate.rails import nacha, plaid, retry
from ledgergate.rails.simbank import Outcome, SimBank

ALICE = Actor("user:alice", "alice")
AGENT = Actor("agent:assistant", "alice")
OPS = Actor("approver:ops1")
T0 = datetime(2026, 11, 2, 15, 0, tzinfo=timezone.utc)


def _submitted(conn, amount=2500):
    p = payments.propose(conn, AGENT, payee="acme-electric", amount_cents=amount)
    payments.consent(conn, ALICE, p["id"], granted_via="api")
    payments.approve(conn, OPS, p["id"], cancel_window_s=0)
    payments.submit_due(conn, now=datetime.now(timezone.utc) + timedelta(seconds=1))
    conn.commit()
    return payments.get(conn, p["id"])


def _count(conn, sql, *args):
    return conn.execute(sql, args).fetchone()["n"]


def _wallet(conn):
    return ledger.balance(conn, "user:alice:wallet")


# ---- Retry policy (pure) ---------------------------------------------------------------

@pytest.mark.parametrize("code", ["R01", "R09"])
def test_retry_policy_allows_two_representments_with_backoff(code):
    first = retry.decide(code, representments_done=0)
    second = retry.decide(code, representments_done=1)
    third = retry.decide(code, representments_done=2)
    assert (first.retry, second.retry, third.retry) == (True, True, False)
    assert first.delay == timedelta(days=2)
    assert second.delay == timedelta(days=4)
    assert third.delay is None


@pytest.mark.parametrize("code", ["R02", "R03", "R04", "R05", "R07", "R10", "R29", "R16", "R20", "R99", "", "r01"])
def test_retry_policy_never_retries_unauthorized_closed_or_unknown_codes(code):
    d = retry.decide(code, representments_done=0)
    assert d.retry is False and d.delay is None


# ---- Returns end in 'returned' with the right ledger effect ----------------------------

@pytest.mark.parametrize("code", ["R01", "R02"])
def test_return_before_settlement_voids_the_hold(conn, code):
    fund(conn, "alice", 10_000)
    p = _submitted(conn)
    # R01 is re-presented twice before it is final; R02 is final at once.
    presentments = 3 if code == "R01" else 1
    bank = SimBank(conn, scenario={p["id"]: [code] * presentments})
    now = T0
    for _ in range(presentments):
        bank.run_cycle(now)
        now += timedelta(days=5)
    conn.commit()

    p = payments.get(conn, p["id"])
    assert p["state"] == "returned" and p["return_code"] == code
    assert _wallet(conn) == {"posted": 10_000, "pending": 0}
    assert _count(conn, "SELECT count(*) AS n FROM transfers WHERE kind='void'") == 1
    assert _count(conn, "SELECT count(*) AS n FROM transfers WHERE kind IN ('post','reversal')") == 0
    assert _count(conn, "SELECT count(*) AS n FROM retry_attempts WHERE payment_id=%s", p["id"]) == presentments - 1
    assert _count(conn, "SELECT count(*) AS n FROM bank_records WHERE kind='entry' AND payment_id=%s",
                  p["id"]) == presentments
    assert ledger.net_of_all_balances(conn) == 0


@pytest.mark.parametrize("code", ["R01", "R02"])
def test_return_after_settlement_writes_a_reversing_entry(conn, code):
    fund(conn, "alice", 10_000)
    p = _submitted(conn)
    bank = SimBank(conn, scenario={p["id"]: Outcome(code, after_settlement=True)})
    bank.run_cycle(T0)
    conn.commit()
    assert payments.get(conn, p["id"])["state"] == "settled"
    assert _wallet(conn) == {"posted": 7500, "pending": 0}

    bank.run_cycle(T0 + timedelta(days=1))
    conn.commit()
    p = payments.get(conn, p["id"])
    assert p["state"] == "returned" and p["return_code"] == code
    assert _wallet(conn) == {"posted": 10_000, "pending": 0}
    assert _count(conn, "SELECT count(*) AS n FROM transfers WHERE kind='reversal'") == 1
    assert ledger.net_of_all_balances(conn) == 0


def test_r01_is_represented_and_then_settles(conn):
    fund(conn, "alice", 10_000)
    p = _submitted(conn)
    bank = SimBank(conn, scenario={p["id"]: ["R01", None]})
    bank.run_cycle(T0)
    conn.commit()
    assert payments.get(conn, p["id"])["state"] == "submitted"  # hold kept, retry scheduled
    assert _wallet(conn) == {"posted": 10_000, "pending": -2500}

    bank.run_cycle(T0 + timedelta(days=1))  # backoff is 2 days: nothing is re-presented yet
    assert _count(conn, "SELECT count(*) AS n FROM bank_records WHERE kind='entry'") == 1

    bank.run_cycle(T0 + timedelta(days=2, minutes=1))
    conn.commit()
    assert payments.get(conn, p["id"])["state"] == "settled"
    assert _wallet(conn) == {"posted": 7500, "pending": 0}
    traces = [r["trace_number"] for r in conn.execute(
        "SELECT trace_number FROM bank_records WHERE kind='entry' AND payment_id=%s ORDER BY id", (p["id"],))]
    assert len(traces) == 2 and traces[0] != traces[1]
    assert _count(conn, "SELECT count(*) AS n FROM retry_attempts WHERE payment_id=%s", p["id"]) == 1


def test_r10_is_never_retried(conn):
    fund(conn, "alice", 10_000)
    p = _submitted(conn)
    bank = SimBank(conn, scenario={p["id"]: ["R10", None]})
    bank.run_cycle(T0)
    bank.run_cycle(T0 + timedelta(days=10))
    conn.commit()
    p = payments.get(conn, p["id"])
    assert p["state"] == "returned" and p["return_code"] == "R10"
    assert _count(conn, "SELECT count(*) AS n FROM retry_attempts") == 0
    assert _count(conn, "SELECT count(*) AS n FROM bank_records WHERE kind='entry'") == 1
    assert _wallet(conn) == {"posted": 10_000, "pending": 0}


def test_settlement_timeout_voids_the_hold(conn):
    fund(conn, "alice", 10_000)
    p = _submitted(conn)
    bank = SimBank(conn, scenario={p["id"]: Outcome.silent()})
    bank.run_cycle(T0)
    assert bank.expire_overdue(T0 + timedelta(days=3), timeout=timedelta(days=4)) == []
    expired = bank.expire_overdue(T0 + timedelta(days=4, minutes=1), timeout=timedelta(days=4))
    conn.commit()
    assert [e["id"] for e in expired] == [p["id"]]
    assert payments.get(conn, p["id"])["state"] == "expired"
    assert _wallet(conn) == {"posted": 10_000, "pending": 0}
    assert _count(conn, "SELECT count(*) AS n FROM transfers WHERE kind='void'") == 1


def test_hold_is_posted_only_when_the_settlement_file_arrives(conn):
    fund(conn, "alice", 10_000)
    p = _submitted(conn)
    bank = SimBank(conn, scenario={})
    text = bank.originate(T0)
    assert text is not None
    assert payments.get(conn, p["id"])["state"] == "submitted"
    assert _wallet(conn)["pending"] == -2500
    files = bank.bank_cycle(T0)
    assert [k for k, _ in files] == ["settlement"]
    assert payments.get(conn, p["id"])["state"] == "submitted"  # file produced, not yet received
    bank.ingest("settlement", files[0][1], T0)
    bank.ingest("settlement", files[0][1], T0)  # the same file twice posts once
    conn.commit()
    assert payments.get(conn, p["id"])["state"] == "settled"
    assert _count(conn, "SELECT count(*) AS n FROM transfers WHERE kind='post'") == 1


# ---- NACHA files -------------------------------------------------------------------------

def _sample_file() -> nacha.NachaFile:
    entries = [
        nacha.Entry("27", "231380104", "TEST00000001", 2500, "PAY1", "TEST USER ONE", "121042880000001"),
        nacha.Entry("27", "121042882", "TEST00000002", 13_37, "PAY2", "TEST USER TWO", "121042880000002",
                    addenda=[nacha.Addenda("bill 2 for acme-electric")]),
        nacha.Entry("22", "231380104", "TEST00000003", 99_999_99, "PAY3", "TEST USER THREE", "121042880000003"),
    ]
    batch = nacha.Batch(company_name="LEDGERGATE", company_id="LEDGERGATE", sec_code="PPD",
                        entry_description="BILLPAY", effective_date=date(2026, 11, 3), odfi="12104288",
                        batch_number=1, entries=entries)
    return nacha.NachaFile(destination="231380104", origin="121042882", destination_name="TEST RDFI",
                           origin_name="LEDGERGATE SIM ODFI", created=datetime(2026, 11, 2, 15, 0),
                           batches=[batch])


def test_routing_check_digit():
    # Hand-computed with weights 3,7,1: 2*3+3*7+1+3*3+8*7+0+1*3+0 = 96 -> 4.
    assert nacha.check_digit("23138010") == "4"
    assert nacha.check_digit("12104288") == "2"
    assert nacha.valid_routing("231380104") and not nacha.valid_routing("231380105")


def test_nacha_round_trip_and_control_totals():
    f = _sample_file()
    text = nacha.write(f)
    lines = text.split("\n")
    assert all(len(line) == 94 for line in lines)
    assert len(lines) % 10 == 0
    assert [line[0] for line in lines[:8]] == ["1", "5", "6", "6", "7", "6", "8", "9"]
    assert all(line == "9" * 94 for line in lines[8:])

    back = nacha.parse(text)
    assert back == f

    # Independent oracle: read control fields straight from the fixed-width text.
    routings = ["23138010", "12104288", "23138010"]
    entry_hash = sum(int(r) for r in routings) % 10**10
    batch_ctl, file_ctl = lines[6], lines[7]
    assert batch_ctl[1:4] == "200"                    # mixed debits and credits
    assert int(batch_ctl[4:10]) == 4                  # 3 entries + 1 addenda
    assert int(batch_ctl[10:20]) == entry_hash
    assert int(batch_ctl[20:32]) == 2500 + 1337       # debits (27)
    assert int(batch_ctl[32:44]) == 9_999_999         # credits (22)
    assert int(file_ctl[1:7]) == 1 and int(file_ctl[7:13]) == 1
    assert int(file_ctl[13:21]) == 4
    assert int(file_ctl[21:31]) == entry_hash
    assert int(file_ctl[31:43]) == 3837 and int(file_ctl[43:55]) == 9_999_999


def test_nacha_return_addenda_round_trip():
    ret = nacha.Entry("26", "121042882", "TEST00000001", 2500, "PAY1", "TEST USER ONE", "231380100000009",
                      addenda=[nacha.ReturnAddenda("R10", "121042880000001", "23138010", "")])
    batch = nacha.Batch(company_name="LEDGERGATE", company_id="LEDGERGATE", sec_code="PPD",
                        entry_description="RETURN", effective_date=date(2026, 11, 4), odfi="23138010",
                        batch_number=1, entries=[ret])
    f = nacha.NachaFile(destination="121042882", origin="231380104", destination_name="LEDGERGATE SIM ODFI",
                        origin_name="TEST RDFI", created=datetime(2026, 11, 4, 9, 30), batches=[batch])
    text = nacha.write(f)
    addenda_line = text.split("\n")[3]
    assert addenda_line[:3] == "799" and addenda_line[3:6] == "R10"
    assert addenda_line[6:21] == "121042880000001"
    assert addenda_line[79:94] == "231380100000009"
    assert nacha.parse(text) == f


def test_simbank_files_are_valid_nacha(conn):
    fund(conn, "alice", 10_000)
    p1, p2 = _submitted(conn, 1000), _submitted(conn, 2000)
    bank = SimBank(conn, scenario={p2["id"]: "R10"})
    out = bank.originate(T0)
    parsed = nacha.parse(out)
    assert sorted(e.amount_cents for b in parsed.batches for e in b.entries) == [1000, 2000]
    returns = dict(bank.bank_cycle(T0))["return"]
    ret = nacha.parse(returns).batches[0].entries[0]
    assert ret.transaction_code == "26" and ret.addenda[0].return_code == "R10"


# ---- moov-io/ach validation ---------------------------------------------------------------

ACH_URL = os.environ.get("ACH_URL", "http://localhost:18080")


def _ach_or_skip():
    try:
        httpx.get(ACH_URL + "/ping", timeout=2).raise_for_status()
    except httpx.HTTPError as e:
        pytest.skip(f"moov-io/ach not reachable at {ACH_URL} ({type(e).__name__}); start the 'ach' compose service")


@pytest.mark.ach
def test_generated_files_validate_in_moov_ach(conn):
    _ach_or_skip()
    fund(conn, "alice", 10_000)
    _submitted(conn, 1000)
    p2 = _submitted(conn, 2000)
    bank = SimBank(conn, scenario={p2["id"]: "R01"})
    texts = {"origination": bank.originate(T0), "sample": nacha.write(_sample_file())}
    texts["return"] = dict(bank.bank_cycle(T0))["return"]
    for name, text in texts.items():
        r = httpx.post(ACH_URL + "/files/create", content=text.encode(),
                       headers={"Content-Type": "text/plain"}, timeout=10)
        body = r.json()
        try:
            assert r.status_code == 200 and not body.get("error"), f"{name}: {r.status_code} {body}"
            v = httpx.get(f"{ACH_URL}/files/{body['id']}/validate", timeout=10)
            assert v.status_code == 200 and not v.json().get("error"), f"{name}: {v.text}"
        finally:
            if body.get("id"):
                httpx.delete(f"{ACH_URL}/files/{body['id']}", timeout=10)


# ---- Plaid Transfer client ----------------------------------------------------------------

@pytest.mark.parametrize("url", ["https://production.plaid.com", "http://sandbox.plaid.com",
                                 "https://sandbox.plaid.com.evil.test", "https://development.plaid.com"])
def test_plaid_client_refuses_any_host_but_sandbox(url):
    with pytest.raises(ValueError, match="sandbox"):
        plaid.PlaidClient("id", "secret", base_url=url)


def test_plaid_client_sends_sandbox_requests():
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.url.host, req.url.path, req.read()))
        return httpx.Response(200, json={"request_id": "r1", "transfer_events": [], "has_more": False})

    c = plaid.PlaidClient("cid", "sec", transport=httpx.MockTransport(handler))
    c.event_sync(after_id=7)
    c.sandbox_transfer_simulate("tr-1", "returned", ach_return_code="R01")
    assert [(h, p) for h, p, _ in seen] == [("sandbox.plaid.com", "/transfer/event/sync"),
                                           ("sandbox.plaid.com", "/sandbox/transfer/simulate")]
    assert b'"after_id":7' in seen[0][2].replace(b" ", b"")
    assert b'"ach_return_code":"R01"' in seen[1][2].replace(b" ", b"")


def test_plaid_client_requires_env_keys(monkeypatch):
    monkeypatch.delenv("PLAID_CLIENT_ID", raising=False)
    monkeypatch.delenv("PLAID_SECRET", raising=False)
    with pytest.raises(plaid.PlaidError, match="PLAID_CLIENT_ID"):
        plaid.PlaidClient.from_env()


def _plaid_return_flow(client, access_token, account_id):
    auth = client.authorization_create(access_token=access_token, account_id=account_id, type="debit",
                                       amount="25.00", legal_name="Test User")["authorization"]
    assert auth["decision"] == "approved"
    tr = client.transfer_create(access_token=access_token, account_id=account_id,
                                authorization_id=auth["id"], description="billpay")["transfer"]
    assert tr["status"] == "pending" and tr["amount"] == "25.00"
    client.sandbox_transfer_simulate(tr["id"], "posted")
    client.sandbox_transfer_simulate(tr["id"], "returned", ach_return_code="R01")
    events = []
    after = 0
    while True:
        page = client.event_sync(after_id=after)
        events += page["transfer_events"]
        if not page["transfer_events"] or not page.get("has_more"):
            break
        after = page["transfer_events"][-1]["event_id"]
    mine = [e for e in events if e["transfer_id"] == tr["id"]]
    assert [e["event_type"] for e in mine][-1] == "returned"
    assert mine[-1]["failure_reason"]["ach_return_code"] == "R01"
    return tr, mine


def test_fake_plaid_has_the_sandbox_shapes(conn):
    fake = plaid.FakePlaid()
    tr, events = _plaid_return_flow(fake, "access-sandbox-fake", "acc-1")
    assert [e["event_type"] for e in events] == ["pending", "posted", "returned"]
    assert set(events[0]) >= {"event_id", "timestamp", "event_type", "account_id", "transfer_id",
                              "transfer_type", "transfer_amount", "failure_reason"}
    n = plaid.sync_to_db(conn, fake)
    n_again = plaid.sync_to_db(conn, fake)
    assert (n, n_again) == (3, 0)
    rows = conn.execute("SELECT event_type, amount_cents, ach_return_code FROM provider_events ORDER BY event_id"
                        ).fetchall()
    assert [(r["event_type"], r["amount_cents"], r["ach_return_code"]) for r in rows] == [
        ("pending", 2500, None), ("posted", 2500, None), ("returned", 2500, "R01")]


@pytest.mark.sandbox
def test_live_plaid_sandbox_return_flow():
    if not (os.environ.get("PLAID_CLIENT_ID") and os.environ.get("PLAID_SECRET")):
        pytest.skip("PLAID_CLIENT_ID and PLAID_SECRET are not set; live Plaid sandbox test skipped")
    client = plaid.PlaidClient.from_env()
    access_token, account_id = client.sandbox_access_token()
    _plaid_return_flow(client, access_token, account_id)
