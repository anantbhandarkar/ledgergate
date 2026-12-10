"""Plaid Transfer sandbox client, an offline fake with the same response shapes, and event sync.

Sandbox only: the client refuses any base URL other than https://sandbox.plaid.com.
Keys come from PLAID_CLIENT_ID and PLAID_SECRET. The client never logs or returns them.
"""

from __future__ import annotations

import itertools
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlsplit

import httpx
from psycopg.types.json import Jsonb

SANDBOX_URL = "https://sandbox.plaid.com"
SANDBOX_INSTITUTION = "ins_109508"  # Plaid's sandbox test institution


class PlaidError(Exception):
    """A Plaid call failed. Carries only Plaid's error type, code and message, never the keys."""


def amount_to_cents(amount: str) -> int:
    return int((Decimal(amount) * 100).to_integral_exact())


def cents_to_amount(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


class PlaidClient:
    def __init__(self, client_id: str, secret: str, *, base_url: str = SANDBOX_URL,
                 transport: httpx.BaseTransport | None = None, timeout: float = 30.0):
        u = urlsplit(base_url)
        if u.scheme != "https" or u.hostname != "sandbox.plaid.com" or u.port not in (None, 443):
            raise ValueError("only https://sandbox.plaid.com is allowed (sandbox only)")
        self._auth = {"client_id": client_id, "secret": secret}
        self._http = httpx.Client(base_url=SANDBOX_URL, transport=transport, timeout=timeout)

    @classmethod
    def from_env(cls, **kw) -> "PlaidClient":
        cid, sec = os.environ.get("PLAID_CLIENT_ID"), os.environ.get("PLAID_SECRET")
        if not cid or not sec:
            raise PlaidError("PLAID_CLIENT_ID and PLAID_SECRET must be set for the Plaid sandbox")
        return cls(cid, sec, **kw)

    def __repr__(self) -> str:  # never show the keys
        return "PlaidClient(sandbox)"

    def _post(self, path: str, body: dict) -> dict:
        r = self._http.post(path, json={**self._auth, **body})
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code != 200:
            raise PlaidError(f"{path}: HTTP {r.status_code} {data.get('error_type')} "
                             f"{data.get('error_code')}: {data.get('error_message')}")
        return data

    # ---- Transfer API -------------------------------------------------------------------

    def authorization_create(self, *, access_token: str, account_id: str, type: str, amount: str,
                             legal_name: str, network: str = "ach", ach_class: str = "ppd") -> dict:
        return self._post("/transfer/authorization/create", {
            "access_token": access_token, "account_id": account_id, "type": type, "network": network,
            "amount": amount, "ach_class": ach_class, "user": {"legal_name": legal_name}})

    def transfer_create(self, *, access_token: str, account_id: str, authorization_id: str,
                        description: str, amount: str | None = None) -> dict:
        body = {"access_token": access_token, "account_id": account_id,
                "authorization_id": authorization_id, "description": description[:15]}
        if amount is not None:
            body["amount"] = amount
        return self._post("/transfer/create", body)

    def event_sync(self, *, after_id: int = 0, count: int = 25) -> dict:
        return self._post("/transfer/event/sync", {"after_id": after_id, "count": count})

    def sandbox_transfer_simulate(self, transfer_id: str, event_type: str, *,
                                  ach_return_code: str | None = None) -> dict:
        body: dict = {"transfer_id": transfer_id, "event_type": event_type}
        if ach_return_code:
            body["failure_reason"] = {"ach_return_code": ach_return_code, "description": "sandbox return"}
        return self._post("/sandbox/transfer/simulate", body)

    # ---- sandbox item setup (for the live test) -----------------------------------------

    def sandbox_access_token(self) -> tuple[str, str]:
        pub = self._post("/sandbox/public_token/create",
                         {"institution_id": SANDBOX_INSTITUTION, "initial_products": ["transfer"]})
        tok = self._post("/item/public_token/exchange", {"public_token": pub["public_token"]})["access_token"]
        accounts = self._post("/accounts/get", {"access_token": tok})["accounts"]
        checking = [a for a in accounts if a.get("subtype") == "checking"] or accounts
        return tok, checking[0]["account_id"]


class FakePlaid:
    """Offline stand-in with the sandbox response shapes. Same method names as PlaidClient."""

    def __init__(self):
        self._auths: dict[str, dict] = {}
        self._transfers: dict[str, dict] = {}
        self._events: list[dict] = []
        self._ids = itertools.count(1)

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    def _request_id(self) -> str:
        return uuid.uuid4().hex[:15]

    def authorization_create(self, *, access_token: str, account_id: str, type: str, amount: str,
                             legal_name: str, network: str = "ach", ach_class: str = "ppd") -> dict:
        a = {"id": str(uuid.uuid4()), "created": self._now(), "decision": "approved",
             "decision_rationale": None, "guarantee_decision": None, "guarantee_decision_rationale": None,
             "payment_risk": None, "rationale_code_override": None,
             "proposed_transfer": {"ach_class": ach_class, "account_id": account_id, "type": type,
                                   "user": {"legal_name": legal_name}, "amount": amount, "network": network,
                                   "iso_currency_code": "USD"}}
        self._auths[a["id"]] = a
        return {"authorization": a, "request_id": self._request_id()}

    def transfer_create(self, *, access_token: str, account_id: str, authorization_id: str,
                        description: str, amount: str | None = None) -> dict:
        a = self._auths[authorization_id]["proposed_transfer"]
        t = {"id": str(uuid.uuid4()), "authorization_id": authorization_id, "ach_class": a["ach_class"],
             "account_id": account_id, "funding_account_id": None, "type": a["type"], "user": a["user"],
             "amount": amount or a["amount"], "description": description[:15], "created": self._now(),
             "status": "pending", "network": a["network"], "cancellable": True, "failure_reason": None,
             "metadata": None, "iso_currency_code": "USD", "standard_return_window": None,
             "unauthorized_return_window": None, "expected_settlement_date": None}
        self._transfers[t["id"]] = t
        self._event(t, "pending", None)
        return {"transfer": dict(t), "request_id": self._request_id()}

    def _event(self, t: dict, event_type: str, failure: dict | None) -> None:
        self._events.append({
            "event_id": next(self._ids), "timestamp": self._now(), "event_type": event_type,
            "account_id": t["account_id"], "funding_account_id": None, "transfer_id": t["id"],
            "origination_account_id": None, "transfer_type": t["type"], "transfer_amount": t["amount"],
            "failure_reason": failure, "sweep_id": None, "sweep_amount": None, "refund_id": None})

    def event_sync(self, *, after_id: int = 0, count: int = 25) -> dict:
        page = [e for e in self._events if e["event_id"] > after_id]
        return {"transfer_events": [dict(e) for e in page[:count]], "has_more": len(page) > count,
                "request_id": self._request_id()}

    def sandbox_transfer_simulate(self, transfer_id: str, event_type: str, *,
                                  ach_return_code: str | None = None) -> dict:
        t = self._transfers[transfer_id]
        failure = ({"ach_return_code": ach_return_code, "description": "sandbox return"}
                   if ach_return_code else None)
        t["status"], t["failure_reason"] = event_type, failure
        self._event(t, event_type, failure)
        return {"request_id": self._request_id()}


def sync_to_db(conn, client, *, provider: str = "plaid", page_size: int = 25) -> int:
    """Pull transfer events after the last stored event_id into provider_events. Returns rows added."""
    after = conn.execute("SELECT coalesce(max(event_id), 0) AS m FROM provider_events WHERE provider = %s",
                         (provider,)).fetchone()["m"]
    added = 0
    while True:
        page = client.event_sync(after_id=after, count=page_size)
        events = page["transfer_events"]
        for e in events:
            failure = e.get("failure_reason") or {}
            row = conn.execute(
                """INSERT INTO provider_events (provider, event_id, rail_ref, event_type, amount_cents,
                                                ach_return_code, occurred_at, raw)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (provider, event_id) DO NOTHING RETURNING id""",
                (provider, e["event_id"], e["transfer_id"], e["event_type"], amount_to_cents(e["transfer_amount"]),
                 failure.get("ach_return_code"), e.get("timestamp"), Jsonb(e)),
            ).fetchone()
            added += row is not None
            after = max(after, e["event_id"])
        if not events or not page.get("has_more"):
            return added
