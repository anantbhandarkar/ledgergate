"""Hash-chained audit log.

Each row stores hash = sha256(prev_hash + canonical JSON of the row body).
Changing any old row breaks every hash after it, so verify() finds the first bad row.
Appends are serialized with a transaction-level advisory lock so that two writers
never read the same prev_hash.
"""

from __future__ import annotations

import hashlib
import json

GENESIS = "0" * 64
_LOCK_ID = 7_310_001


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _hash(prev_hash: str, actor: str, action: str, subject: str, data: dict) -> str:
    body = canonical({"actor": actor, "action": action, "subject": subject, "data": data})
    return hashlib.sha256((prev_hash + body).encode()).hexdigest()


def append(conn, actor: str, action: str, subject: str, data: dict | None = None) -> str:
    data = json.loads(canonical(data or {}))
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_ID,))
    row = conn.execute("SELECT hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
    prev = (row["hash"] if isinstance(row, dict) else row[0]) if row else GENESIS
    h = _hash(prev, actor, action, subject, data)
    conn.execute(
        "INSERT INTO audit_log (actor, action, subject, data, prev_hash, hash) VALUES (%s,%s,%s,%s,%s,%s)",
        (actor, action, subject, json.dumps(data), prev, h),
    )
    return h


def verify(conn) -> tuple[bool, int | None]:
    """Walk the chain. Return (True, None) or (False, seq of the first bad row)."""
    prev = GENESIS
    cur = conn.execute("SELECT seq, actor, action, subject, data, prev_hash, hash FROM audit_log ORDER BY seq")
    for r in cur:
        r = r if isinstance(r, dict) else dict(zip(("seq", "actor", "action", "subject", "data", "prev_hash", "hash"), r))
        if r["prev_hash"] != prev or _hash(prev, r["actor"], r["action"], r["subject"], r["data"]) != r["hash"]:
            return False, r["seq"]
        prev = r["hash"]
    return True, None
