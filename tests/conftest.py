"""Test harness.

The session builds one migrated template database. Each test gets a fresh copy
(CREATE DATABASE ... TEMPLATE), so tests are isolated and can run in parallel.
"""

from __future__ import annotations

import os
import uuid

import psycopg
import pytest

from ledgergate import db

ADMIN_URL = os.environ.get("LEDGERGATE_PG_ADMIN_URL", "postgresql://postgres:postgres@localhost:55432/postgres")


def _url_for(name: str) -> str:
    base, _, _ = ADMIN_URL.rpartition("/")
    return f"{base}/{name}"


def _admin(sql: str) -> None:
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        conn.execute(sql)


@pytest.fixture(scope="session")
def template_db():
    name = f"lg_tpl_{uuid.uuid4().hex[:8]}"
    _admin(f'CREATE DATABASE "{name}"')
    db.migrate(_url_for(name))
    yield name
    _admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def fresh_db(template_db, monkeypatch):
    """A fresh migrated database for one test. Sets DATABASE_URL and resets the pool."""
    name = f"lg_t_{uuid.uuid4().hex[:10]}"
    _admin(f'CREATE DATABASE "{name}" TEMPLATE "{template_db}"')
    url = _url_for(name)
    monkeypatch.setenv("DATABASE_URL", url)
    db.close_pool()
    yield url
    db.close_pool()
    _admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def conn(fresh_db):
    """One autocommit-off connection for direct ledger tests."""
    with psycopg.connect(fresh_db, row_factory=psycopg.rows.dict_row) as c:
        yield c


# ---- Live API for concurrency tests -------------------------------------------------

TOKENS = {
    "tok-alice": {"actor": "user:alice", "user_ref": "alice"},
    "tok-bob": {"actor": "user:bob", "user_ref": "bob"},
    "tok-agent": {"actor": "agent:assistant", "user_ref": "alice"},
    "tok-ops": {"actor": "approver:ops1"},
    "tok-system": {"actor": "system:scheduler"},
}


@pytest.fixture
def tokens(monkeypatch):
    import json

    monkeypatch.setenv("LEDGERGATE_TOKENS", json.dumps(TOKENS))
    return TOKENS


@pytest.fixture
def live_api(fresh_db, tokens):
    """Run the real FastAPI app under uvicorn on a free port, in a thread."""
    import socket
    import threading
    import time

    import httpx
    import uvicorn

    from ledgergate.api import create_app

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            httpx.get(base + "/health", timeout=0.5)
            break
        except httpx.HTTPError:
            time.sleep(0.05)
    yield base
    server.should_exit = True
    thread.join(timeout=5)


def fund(conn, user_ref: str, cents: int) -> None:
    """Payday: move test money into a user's wallet."""
    from ledgergate import ledger, payments

    payments.ensure_core_accounts(conn)
    ledger.ensure_account(conn, f"user:{user_ref}:wallet", "liability")
    ledger.transfer(conn, [("bank:operating", "debit", cents), (f"user:{user_ref}:wallet", "credit", cents)],
                    memo="test payday")
    conn.commit()
