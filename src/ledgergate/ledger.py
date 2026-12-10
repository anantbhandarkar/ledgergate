"""Double-entry ledger API.

Every function runs inside the caller's transaction and never commits.
The database enforces the rules (balanced transfers, append-only rows,
one resolution per hold, one reversal per transfer). This module only
writes rows. That way a bug here cannot break the books.

Amounts are integer cents. A leg is (account_code, 'debit' | 'credit', cents).
"""

from __future__ import annotations

Leg = tuple[str, str, int]

# Accounts on the left of the accounting equation grow with debits.
DEBIT_NORMAL = {"asset", "expense"}
POSTED_KINDS = ("single", "post", "reversal")


def ensure_account(conn, code: str, kind: str) -> int:
    row = conn.execute(
        """INSERT INTO accounts (code, kind) VALUES (%s, %s)
           ON CONFLICT (code) DO NOTHING RETURNING id""",
        (code, kind),
    ).fetchone()
    if row is None:
        row = conn.execute("SELECT id, kind FROM accounts WHERE code = %s", (code,)).fetchone()
        if _get(row, "kind", 1) != kind:
            raise ValueError(f"account {code} exists with kind {_get(row, 'kind', 1)}, not {kind}")
    return _get(row, "id", 0)


def _get(row, name: str, idx: int):
    return row[name] if isinstance(row, dict) else row[idx]


def _account_id(conn, code: str) -> int:
    row = conn.execute("SELECT id FROM accounts WHERE code = %s", (code,)).fetchone()
    if row is None:
        raise KeyError(f"unknown account {code}")
    return _get(row, "id", 0)


def _insert(conn, kind: str, legs: list[Leg], *, memo=None, external_ref=None,
            pending_id=None, reverses_id=None) -> int:
    row = conn.execute(
        """INSERT INTO transfers (kind, pending_id, reverses_id, external_ref, memo)
           VALUES (%s, %s, %s, %s, %s) RETURNING id""",
        (kind, pending_id, reverses_id, external_ref, memo),
    ).fetchone()
    tid = _get(row, "id", 0)
    for code, side, cents in legs:
        if side not in ("debit", "credit"):
            raise ValueError(f"bad side {side}")
        conn.execute(
            "INSERT INTO entries (transfer_id, account_id, side, amount_cents) VALUES (%s, %s, %s, %s)",
            (tid, _account_id(conn, code), side, int(cents)),
        )
    return tid


def _legs_of(conn, transfer_id: int) -> list[Leg]:
    rows = conn.execute(
        """SELECT a.code, e.side, e.amount_cents FROM entries e
           JOIN accounts a ON a.id = e.account_id
           WHERE e.transfer_id = %s ORDER BY e.id""",
        (transfer_id,),
    ).fetchall()
    return [(_get(r, "code", 0), _get(r, "side", 1), _get(r, "amount_cents", 2)) for r in rows]


def _kind_of(conn, transfer_id: int) -> str:
    row = conn.execute("SELECT kind FROM transfers WHERE id = %s", (transfer_id,)).fetchone()
    if row is None:
        raise KeyError(f"unknown transfer {transfer_id}")
    return _get(row, "kind", 0)


def transfer(conn, legs: list[Leg], *, memo=None, external_ref=None) -> int:
    """Post a balanced transfer now."""
    return _insert(conn, "single", legs, memo=memo, external_ref=external_ref)


def hold(conn, legs: list[Leg], *, memo=None, external_ref=None) -> int:
    """Phase 1: reserve funds. Counts as 'pending' until post() or void()."""
    return _insert(conn, "pending", legs, memo=memo, external_ref=external_ref)


def post(conn, pending_id: int) -> int:
    """Phase 2a: make the hold real. The unique pending_id makes a second resolution fail."""
    if _kind_of(conn, pending_id) != "pending":
        raise ValueError(f"transfer {pending_id} is not a hold")
    return _insert(conn, "post", _legs_of(conn, pending_id), pending_id=pending_id)


def void(conn, pending_id: int) -> int:
    """Phase 2b: release the hold. Writes no entries."""
    if _kind_of(conn, pending_id) != "pending":
        raise ValueError(f"transfer {pending_id} is not a hold")
    return _insert(conn, "void", [], pending_id=pending_id)


def reverse(conn, transfer_id: int, *, memo=None) -> int:
    """Undo a posted transfer with new, mirror-image entries. History stays intact."""
    if _kind_of(conn, transfer_id) not in POSTED_KINDS:
        raise ValueError(f"transfer {transfer_id} is not posted")
    flipped = [(c, "credit" if s == "debit" else "debit", a) for c, s, a in _legs_of(conn, transfer_id)]
    return _insert(conn, "reversal", flipped, reverses_id=transfer_id, memo=memo)


def balance(conn, code: str) -> dict[str, int]:
    """Signed balance on the account's normal side: posted and still-pending holds."""
    row = conn.execute(
        """SELECT a.kind,
             coalesce(sum(CASE WHEN e.side='debit' THEN e.amount_cents ELSE -e.amount_cents END)
                      FILTER (WHERE t.kind IN ('single','post','reversal')), 0) AS posted,
             coalesce(sum(CASE WHEN e.side='debit' THEN e.amount_cents ELSE -e.amount_cents END)
                      FILTER (WHERE t.kind = 'pending'
                              AND NOT EXISTS (SELECT 1 FROM transfers r WHERE r.pending_id = t.id)), 0) AS pending
           FROM accounts a
           LEFT JOIN entries e ON e.account_id = a.id
           LEFT JOIN transfers t ON t.id = e.transfer_id
           WHERE a.code = %s GROUP BY a.kind""",
        (code,),
    ).fetchone()
    if row is None:
        raise KeyError(f"unknown account {code}")
    sign = 1 if _get(row, "kind", 0) in DEBIT_NORMAL else -1
    return {"posted": sign * int(_get(row, "posted", 1)), "pending": sign * int(_get(row, "pending", 2))}


def trial_balance(conn) -> dict[str, int]:
    row = conn.execute(
        """SELECT coalesce(sum(amount_cents) FILTER (WHERE side='debit'), 0) AS debits,
                  coalesce(sum(amount_cents) FILTER (WHERE side='credit'), 0) AS credits,
                  (SELECT count(*) FROM transfers) AS transfers
           FROM entries"""
    ).fetchone()
    return {k: int(_get(row, k, i)) for i, k in enumerate(("debits", "credits", "transfers"))}


def net_of_all_balances(conn) -> int:
    """Assets + expenses - (liabilities + equity + income), over posted and pending rows. Must be 0."""
    rows = conn.execute("SELECT code, kind FROM accounts").fetchall()
    total = 0
    for r in rows:
        b = balance(conn, _get(r, "code", 0))
        sign = 1 if _get(r, "kind", 1) in DEBIT_NORMAL else -1
        total += sign * (b["posted"] + b["pending"])
    return total
