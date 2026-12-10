"""Idempotency-Key handling (modelled on Stripe's idempotent requests).

The key row and the work commit in ONE transaction:
- First request inserts the key, does the work, saves the response, commits.
- A parallel request with the same key blocks on the unique index until the
  first commits, then reads and replays the saved response.
- Same key with a different body -> 422.
- If the work fails, the transaction rolls back and the key is free again.
"""

from __future__ import annotations

import hashlib
import json
from typing import Callable

from ledgergate.audit import canonical


class IdempotencyMismatch(Exception):
    pass


def request_hash(method: str, path: str, body: dict) -> str:
    return hashlib.sha256(canonical({"m": method, "p": path, "b": body}).encode()).hexdigest()


def run(conn, scope: str, key: str, req_hash: str, work: Callable[[], tuple[int, dict]]) -> tuple[int, dict, bool]:
    """Return (status_code, response_body, replayed). Caller owns no open transaction."""
    with conn.transaction():
        inserted = conn.execute(
            """INSERT INTO idempotency_keys (scope, key, request_hash) VALUES (%s, %s, %s)
               ON CONFLICT (scope, key) DO NOTHING RETURNING key""",
            (scope, key, req_hash),
        ).fetchone()
        if inserted:
            status, body = work()
            conn.execute(
                "UPDATE idempotency_keys SET status_code = %s, response = %s WHERE scope = %s AND key = %s",
                (status, json.dumps(body, default=str), scope, key),
            )
            return status, json.loads(json.dumps(body, default=str)), False
        row = conn.execute(
            "SELECT request_hash, status_code, response FROM idempotency_keys WHERE scope = %s AND key = %s",
            (scope, key),
        ).fetchone()
    if row["request_hash"] != req_hash:
        raise IdempotencyMismatch("Idempotency-Key was already used with a different request body")
    return row["status_code"], row["response"], True
