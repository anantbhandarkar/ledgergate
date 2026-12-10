"""Milestone 2: Idempotency-Key.

Proof: 50 parallel POSTs with one key create exactly 1 payment. A replay
returns the saved response. The same key with a new amount returns 422.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg

H_ALICE = {"Authorization": "Bearer tok-alice"}


def _post(base, key, amount, headers=H_ALICE):
    return httpx.post(
        f"{base}/payments",
        json={"payee": "acme-electric", "amount_cents": amount},
        headers={**headers, "Idempotency-Key": key},
        timeout=30,
    )


def test_fifty_parallel_requests_with_one_key_create_one_payment(live_api, fresh_db):
    with ThreadPoolExecutor(max_workers=50) as pool:
        responses = list(pool.map(lambda _: _post(live_api, "key-123", 4200), range(50)))
    assert {r.status_code for r in responses} == {201}
    ids = {r.json()["id"] for r in responses}
    assert len(ids) == 1
    replays = [r for r in responses if r.headers.get("Idempotent-Replayed") == "true"]
    assert len(replays) == 49
    with psycopg.connect(fresh_db) as c:
        assert c.execute("SELECT count(*) FROM payments").fetchone()[0] == 1


def test_same_key_with_new_amount_returns_422(live_api):
    assert _post(live_api, "key-x", 1000).status_code == 201
    r = _post(live_api, "key-x", 9999)
    assert r.status_code == 422
    assert "Idempotency-Key" in r.json()["detail"]


def test_keys_are_scoped_per_caller(live_api):
    a = _post(live_api, "shared-key", 1000)
    b = _post(live_api, "shared-key", 1000, headers={"Authorization": "Bearer tok-bob"})
    assert a.status_code == b.status_code == 201
    assert a.json()["id"] != b.json()["id"]


def test_missing_key_is_rejected(live_api):
    r = httpx.post(f"{live_api}/payments", json={"payee": "x", "amount_cents": 1}, headers=H_ALICE)
    assert r.status_code == 400


def test_failed_request_does_not_burn_the_key(live_api):
    bad = _post(live_api, "key-retry", -5)
    assert bad.status_code == 422
    good = httpx.post(
        f"{live_api}/payments",
        json={"payee": "acme-electric", "amount_cents": 5},
        headers={**H_ALICE, "Idempotency-Key": "key-retry"},
    )
    # A rejected body never stored a response, so the client can fix it and retry.
    assert good.status_code == 201
