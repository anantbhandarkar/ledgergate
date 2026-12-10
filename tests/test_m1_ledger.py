"""Milestone 1: the double-entry ledger.

Proof: 10,000 random transfers (multi-leg, holds, posts, voids, reversals).
After all of them, total debits equal total credits, and every unbalanced
transfer that we try is rejected by the database itself.
"""

from __future__ import annotations

import random

import psycopg
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ledgergate import ledger

KINDS = ["asset", "liability", "equity", "income", "expense"]


def _accounts(conn, n=12):
    codes = []
    for i in range(n):
        code = f"acct:{i}"
        ledger.ensure_account(conn, code, KINDS[i % len(KINDS)])
        codes.append(code)
    conn.commit()
    return codes


def _random_legs(rng: random.Random, codes: list[str]) -> list[ledger.Leg]:
    """A balanced random transfer with 2 to 5 legs."""
    total = rng.randint(1, 1_000_000)
    n_debit = rng.randint(1, 2)
    n_credit = rng.randint(1, 3)

    def split(amount: int, parts: int) -> list[int]:
        if parts == 1 or amount < parts:
            return [amount]
        cuts = sorted(rng.sample(range(1, amount), parts - 1))
        return [b - a for a, b in zip([0, *cuts], [*cuts, amount])]

    legs = [(rng.choice(codes), "debit", a) for a in split(total, n_debit)]
    legs += [(rng.choice(codes), "credit", a) for a in split(total, n_credit)]
    return legs


def test_ten_thousand_random_transfers_keep_debits_equal_to_credits(conn):
    rng = random.Random(20261210)
    codes = _accounts(conn)
    posted: list[int] = []
    pending: list[int] = []
    for i in range(10_000):
        roll = rng.random()
        if roll < 0.6:
            posted.append(ledger.transfer(conn, _random_legs(rng, codes), memo=f"t{i}"))
        elif roll < 0.8:
            pending.append(ledger.hold(conn, _random_legs(rng, codes), memo=f"h{i}"))
        elif roll < 0.9 and pending:
            pid = pending.pop(rng.randrange(len(pending)))
            if rng.random() < 0.5:
                posted.append(ledger.post(conn, pid))
            else:
                ledger.void(conn, pid)
        elif posted:
            ledger.reverse(conn, posted.pop(rng.randrange(len(posted))), memo=f"r{i}")
        if i % 500 == 0:
            conn.commit()
    conn.commit()

    tb = ledger.trial_balance(conn)
    assert tb["transfers"] >= 9_000
    assert tb["debits"] == tb["credits"]
    # Per-transfer check, straight from the rows.
    bad = conn.execute(
        """SELECT transfer_id FROM entries GROUP BY transfer_id
           HAVING sum(amount_cents) FILTER (WHERE side='debit')
               <> sum(amount_cents) FILTER (WHERE side='credit')"""
    ).fetchall()
    assert bad == []
    # The signed balances of all accounts net to zero (assets + expenses = the rest).
    assert ledger.net_of_all_balances(conn) == 0


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    debit=st.integers(min_value=1, max_value=10**9),
    delta=st.integers(min_value=1, max_value=10**6),
)
def test_unbalanced_transfer_is_rejected_by_the_database(fresh_db, debit, delta):
    with psycopg.connect(fresh_db) as c:
        ledger.ensure_account(c, "a", "asset")
        ledger.ensure_account(c, "b", "liability")
        c.commit()
        with pytest.raises(psycopg.errors.RaiseException, match="unbalanced"):
            ledger.transfer(c, [("a", "debit", debit), ("b", "credit", debit + delta)])
            c.commit()
        c.rollback()


def test_ledger_rows_are_append_only(conn):
    ledger.ensure_account(conn, "a", "asset")
    ledger.ensure_account(conn, "b", "liability")
    tid = ledger.transfer(conn, [("a", "debit", 100), ("b", "credit", 100)])
    conn.commit()
    for sql in (
        "UPDATE entries SET amount_cents = 1 WHERE transfer_id = %s",
        "DELETE FROM entries WHERE transfer_id = %s",
        "DELETE FROM transfers WHERE id = %s",
    ):
        with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
            conn.execute(sql, (tid,))
        conn.rollback()


def test_hold_counts_as_pending_until_posted(conn):
    ledger.ensure_account(conn, "user:1", "liability")
    ledger.ensure_account(conn, "clearing", "asset")
    hid = ledger.hold(conn, [("user:1", "debit", 500), ("clearing", "credit", 500)])
    conn.commit()
    assert ledger.balance(conn, "user:1") == {"posted": 0, "pending": -500}
    ledger.post(conn, hid)
    conn.commit()
    assert ledger.balance(conn, "user:1") == {"posted": -500, "pending": 0}


def test_hold_resolves_only_once(conn):
    ledger.ensure_account(conn, "a", "asset")
    ledger.ensure_account(conn, "b", "liability")
    hid = ledger.hold(conn, [("a", "debit", 10), ("b", "credit", 10)])
    ledger.void(conn, hid)
    conn.commit()
    assert ledger.balance(conn, "a") == {"posted": 0, "pending": 0}
    with pytest.raises(psycopg.errors.UniqueViolation):
        ledger.post(conn, hid)
    conn.rollback()


def test_reversal_restores_balances_and_happens_once(conn):
    ledger.ensure_account(conn, "a", "asset")
    ledger.ensure_account(conn, "b", "liability")
    tid = ledger.transfer(conn, [("a", "debit", 700), ("b", "credit", 700)])
    ledger.reverse(conn, tid, memo="undo")
    conn.commit()
    assert ledger.balance(conn, "a")["posted"] == 0
    assert ledger.balance(conn, "b")["posted"] == 0
    with pytest.raises(psycopg.errors.UniqueViolation):
        ledger.reverse(conn, tid, memo="again")
    conn.rollback()
