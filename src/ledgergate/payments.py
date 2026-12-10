"""Payment state machine.

    proposed -> consented -> approved -> pending -> submitted -> settled -> reversed
         \\          \\           \\         \\           \\-> returned | expired
          \\-> canceled (any state before 'submitted')            settled -> returned

Rules that money depends on:
- Only the owning user can consent. Consent caps payee and amount.
- Agents and systems can never approve. An approver or the owning user approves.
- Approval places a ledger hold and starts the cancel window ('pending').
- Only submit_due() moves 'pending' to 'submitted', and only after the window ends
  and while consent is still active.
- After submit, cancel is refused. A settled payment is undone only by a reversing entry.

Every transition writes a payment_events row, an audit_log row and an outbox event
in the caller's transaction.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ledgergate import audit, events, ledger

TRANSITIONS: dict[str, set[str]] = {
    "proposed": {"consented", "canceled"},
    "consented": {"approved", "canceled"},
    "approved": {"pending", "canceled"},
    "pending": {"submitted", "canceled"},
    "submitted": {"settled", "returned", "expired"},
    "settled": {"reversed", "returned"},
    "returned": set(),
    "reversed": set(),
    "canceled": set(),
    "expired": set(),
}
CANCELABLE = {"proposed", "consented", "approved", "pending"}
BANK_ACCOUNT = "bank:operating"
MAX_AMOUNT_CENTS = 500_000  # 5,000.00 per bill in this learning project


def cancel_window_s() -> int:
    """The one place that reads the cancel window (seconds). API and MCP server both use it."""
    import os

    return int(os.environ.get("LEDGERGATE_CANCEL_WINDOW_S", "600"))


class PaymentError(Exception):
    """A rule refused the action. The API maps it to 409 or 403."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Actor:
    """Who acts. Comes from the bearer token, never from a request body."""

    id: str                 # 'user:alice', 'agent:assistant', 'approver:ops1', 'system:bank'
    user_ref: str | None = None  # the user that a user or agent token is bound to

    @property
    def kind(self) -> str:
        return self.id.split(":", 1)[0]


def wallet(user_ref: str) -> str:
    return f"user:{user_ref}:wallet"


def ensure_core_accounts(conn) -> None:
    ledger.ensure_account(conn, BANK_ACCOUNT, "asset")


def get(conn, payment_id: int, *, lock: bool = False) -> dict:
    sql = "SELECT * FROM payments WHERE id = %s" + (" FOR UPDATE" if lock else "")
    row = conn.execute(sql, (payment_id,)).fetchone()
    if row is None:
        raise PaymentError(f"payment {payment_id} not found", 404)
    return dict(row)


def _move(conn, p: dict, to: str, actor: Actor, **fields) -> dict:
    if to not in TRANSITIONS[p["state"]]:
        raise PaymentError(f"cannot move payment {p['id']} from {p['state']} to {to}")
    sets = ", ".join([f"{k} = %s" for k in fields] + ["state = %s", "updated_at = now()"])
    row = conn.execute(
        f"UPDATE payments SET {sets} WHERE id = %s RETURNING *",
        (*fields.values(), to, p["id"]),
    ).fetchone()
    _record(conn, dict(row), p["state"], actor)
    return dict(row)


def _record(conn, p: dict, from_state: str | None, actor: Actor) -> None:
    conn.execute(
        "INSERT INTO payment_events (payment_id, from_state, to_state, actor) VALUES (%s, %s, %s, %s)",
        (p["id"], from_state, p["state"], actor.id),
    )
    body = {"payment_id": p["id"], "from_state": from_state, "to_state": p["state"],
            "amount_cents": p["amount_cents"], "payee": p["payee"], "user_ref": p["user_ref"],
            "return_code": p.get("return_code")}
    audit.append(conn, actor.id, f"payment.{p['state']}", f"payment:{p['id']}", body)
    events.enqueue(conn, events.TOPIC_PAYMENTS, str(p["id"]), body)


def propose(conn, actor: Actor, *, payee: str, amount_cents: int) -> dict:
    if actor.kind not in ("user", "agent") or not actor.user_ref:
        raise PaymentError("only a user or a user-bound agent can propose", 403)
    if not isinstance(amount_cents, int) or isinstance(amount_cents, bool) or not 0 < amount_cents <= MAX_AMOUNT_CENTS:
        raise PaymentError(f"amount_cents must be 1..{MAX_AMOUNT_CENTS}", 422)
    if not payee or len(payee) > 64:
        raise PaymentError("payee must be 1..64 characters", 422)
    row = conn.execute(
        "INSERT INTO payments (user_ref, payee, amount_cents, proposed_by) VALUES (%s, %s, %s, %s) RETURNING *",
        (actor.user_ref, payee, amount_cents, actor.id),
    ).fetchone()
    p = dict(row)
    _record(conn, p, None, actor)
    return p


def consent(conn, actor: Actor, payment_id: int, *, granted_via: str) -> dict:
    p = get(conn, payment_id, lock=True)
    if actor.kind != "user" or actor.user_ref != p["user_ref"]:
        raise PaymentError("only the owning user can consent", 403)
    c = conn.execute(
        """INSERT INTO consents (user_ref, payee, max_amount_cents, granted_via)
           VALUES (%s, %s, %s, %s) RETURNING id""",
        (p["user_ref"], p["payee"], p["amount_cents"], granted_via),
    ).fetchone()
    audit.append(conn, actor.id, "consent.granted", f"consent:{c['id']}",
                 {"payment_id": p["id"], "granted_via": granted_via, "max_amount_cents": p["amount_cents"]})
    return _move(conn, p, "consented", actor, consent_id=c["id"])


def _active_consent(conn, p: dict) -> dict | None:
    if p["consent_id"] is None:
        return None
    c = conn.execute("SELECT * FROM consents WHERE id = %s", (p["consent_id"],)).fetchone()
    if c is None or c["revoked_at"] is not None:
        return None
    if c["user_ref"] != p["user_ref"] or c["payee"] != p["payee"] or p["amount_cents"] > c["max_amount_cents"]:
        return None
    return c


def approve(conn, actor: Actor, payment_id: int, *, cancel_window_s: int) -> dict:
    p = get(conn, payment_id, lock=True)
    owner = actor.kind == "user" and actor.user_ref == p["user_ref"]
    if not (actor.kind == "approver" or owner):
        raise PaymentError("only an approver or the owning user can approve", 403)
    if actor.id == p["proposed_by"] and not owner:
        raise PaymentError("the proposer cannot approve its own payment", 403)
    if p["state"] != "consented" or _active_consent(conn, p) is None:
        raise PaymentError("cannot approve without active consent")
    ensure_core_accounts(conn)
    ledger.ensure_account(conn, wallet(p["user_ref"]), "liability")
    # Lock the wallet row so that two approvals cannot both pass the balance check.
    conn.execute("SELECT id FROM accounts WHERE code = %s FOR UPDATE", (wallet(p["user_ref"]),))
    bal = ledger.balance(conn, wallet(p["user_ref"]))
    if bal["posted"] + bal["pending"] < p["amount_cents"]:
        raise PaymentError("insufficient available balance")
    p = _move(conn, p, "approved", actor, approved_by=actor.id)
    hold_id = ledger.hold(
        conn,
        [(wallet(p["user_ref"]), "debit", p["amount_cents"]), (BANK_ACCOUNT, "credit", p["amount_cents"])],
        memo=f"hold payment {p['id']}", external_ref=f"payment:{p['id']}",
    )
    window_end = datetime.now(timezone.utc) + timedelta(seconds=cancel_window_s)
    return _move(conn, p, "pending", actor, hold_transfer_id=hold_id, cancel_after=window_end)


def cancel(conn, actor: Actor, payment_id: int) -> dict:
    p = get(conn, payment_id, lock=True)
    allowed = (actor.kind == "approver" or actor.user_ref == p["user_ref"]
               or actor.id == p["proposed_by"] or actor.kind == "system")
    if not allowed:
        raise PaymentError("not allowed to cancel this payment", 403)
    if p["state"] not in CANCELABLE:
        raise PaymentError(f"cannot cancel a {p['state']} payment; only a reversal can undo it")
    if p["hold_transfer_id"] is not None:
        ledger.void(conn, p["hold_transfer_id"])
    return _move(conn, p, "canceled", actor)


def revoke_consent(conn, actor: Actor, consent_id: int) -> list[dict]:
    c = conn.execute("SELECT * FROM consents WHERE id = %s FOR UPDATE", (consent_id,)).fetchone()
    if c is None:
        raise PaymentError("consent not found", 404)
    if actor.kind != "user" or actor.user_ref != c["user_ref"]:
        raise PaymentError("only the owning user can revoke consent", 403)
    conn.execute("UPDATE consents SET revoked_at = now() WHERE id = %s AND revoked_at IS NULL", (consent_id,))
    audit.append(conn, actor.id, "consent.revoked", f"consent:{consent_id}", {})
    ids = [r["id"] for r in conn.execute(
        "SELECT id FROM payments WHERE consent_id = %s AND state = ANY(%s) ORDER BY id",
        (consent_id, list(CANCELABLE)),
    )]
    return [cancel(conn, Actor("system:consent"), pid) for pid in ids]


def submit_due(conn, *, now: datetime | None = None) -> list[dict]:
    """Move payments whose cancel window ended to 'submitted'. Revoked consent cancels instead."""
    now = now or datetime.now(timezone.utc)
    system = Actor("system:scheduler")
    rows = conn.execute(
        """SELECT * FROM payments WHERE state = 'pending' AND cancel_after <= %s
           ORDER BY id FOR UPDATE SKIP LOCKED""",
        (now,),
    ).fetchall()
    out = []
    for row in rows:
        p = dict(row)
        if p["approved_by"] is None or _active_consent(conn, p) is None:
            cancel(conn, system, p["id"])
            continue
        out.append(_move(conn, p, "submitted", system))
    return out


def settle(conn, actor: Actor, payment_id: int) -> dict:
    """The bank file confirms the money left. Post the hold."""
    _require_system(actor)
    p = get(conn, payment_id, lock=True)
    if p["state"] != "submitted":
        raise PaymentError(f"cannot settle a {p['state']} payment")
    ledger.post(conn, p["hold_transfer_id"])
    return _move(conn, p, "settled", actor)


def mark_returned(conn, actor: Actor, payment_id: int, return_code: str) -> dict:
    """An ACH return. Before settlement: void the hold. After: reverse the posted entry."""
    _require_system(actor)
    p = get(conn, payment_id, lock=True)
    if p["state"] == "submitted":
        ledger.void(conn, p["hold_transfer_id"])
    elif p["state"] == "settled":
        ledger.reverse(conn, _post_of(conn, p), memo=f"ACH return {return_code}")
    else:
        raise PaymentError(f"cannot return a {p['state']} payment")
    return _move(conn, p, "returned", actor, return_code=return_code)


def expire(conn, actor: Actor, payment_id: int) -> dict:
    """No settlement file before the deadline: void the hold."""
    _require_system(actor)
    p = get(conn, payment_id, lock=True)
    if p["state"] != "submitted":
        raise PaymentError(f"cannot expire a {p['state']} payment")
    ledger.void(conn, p["hold_transfer_id"])
    return _move(conn, p, "expired", actor)


def reverse(conn, actor: Actor, payment_id: int, *, reason: str) -> dict:
    """Undo a settled payment with a reversing ledger entry (refund, error correction)."""
    if actor.kind not in ("approver", "system"):
        raise PaymentError("only an approver or a system can reverse", 403)
    p = get(conn, payment_id, lock=True)
    if p["state"] != "settled":
        raise PaymentError(f"cannot reverse a {p['state']} payment")
    ledger.reverse(conn, _post_of(conn, p), memo=f"reversal: {reason}")
    return _move(conn, p, "reversed", actor)


def _post_of(conn, p: dict) -> int:
    row = conn.execute("SELECT id FROM transfers WHERE pending_id = %s AND kind = 'post'",
                       (p["hold_transfer_id"],)).fetchone()
    if row is None:
        raise PaymentError(f"payment {p['id']} has no posted transfer")
    return row["id"]


def _require_system(actor: Actor) -> None:
    if actor.kind != "system":
        raise PaymentError("only a system actor can record bank outcomes", 403)


def set_rail(conn, payment_id: int, rail: str, rail_ref: str) -> None:
    conn.execute("UPDATE payments SET rail = %s, rail_ref = %s, updated_at = now() WHERE id = %s",
                 (rail, rail_ref, payment_id))
