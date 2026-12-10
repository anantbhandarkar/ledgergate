"""Card disputes from Stripe test-mode webhooks.

Accounts (all created on first use):
  stripe:receivable   asset    money Stripe owes us for captured charges
  disputes:holding    asset    disputed money Stripe has taken back, not yet decided
  disputes:fees       expense  dispute fees
  disputes:losses     expense  disputes we lost

Entries:
  charge.succeeded     debit receivable,  credit user wallet
  dispute.created      debit holding,     credit receivable        (Stripe withdrew the amount)
                       debit fees,        credit receivable        (and charged the fee)
  dispute.closed won   debit receivable,  credit holding           (Stripe returned the amount)
  dispute.closed lost  debit losses,      credit holding           (write-off)

The user wallet is not touched by a dispute: the platform carries the risk. After a case
closes, disputes:holding is zero. Every call runs in the caller's transaction. The Stripe
event id is inserted first, so a replayed event does nothing, and a failed event leaves
no trace (Stripe retries it).
"""

from __future__ import annotations

from ledgergate import audit, events, ledger

ACTOR = "system:stripe"
RECEIVABLE = "stripe:receivable"
HOLDING = "disputes:holding"
FEES = "disputes:fees"
LOSSES = "disputes:losses"
DEFAULT_FEE_CENTS = 1500  # Stripe's US test-mode dispute fee, used when the event has no fee


class DisputeError(Exception):
    """The event cannot apply yet or at all. The route answers 409 and Stripe retries."""


def _accounts(conn) -> None:
    ledger.ensure_account(conn, RECEIVABLE, "asset")
    ledger.ensure_account(conn, HOLDING, "asset")
    ledger.ensure_account(conn, FEES, "expense")
    ledger.ensure_account(conn, LOSSES, "expense")


def _one(conn, sql: str, args: tuple):
    return conn.execute(sql, args).fetchone()


def _fee(obj: dict) -> int:
    bts = obj.get("balance_transactions") or []
    fee = sum(int(bt.get("fee", 0)) for bt in bts if isinstance(bt, dict))
    return fee if bts else DEFAULT_FEE_CENTS


def _emit(conn, action: str, subject: str, data: dict) -> None:
    audit.append(conn, ACTOR, action, subject, data)
    events.enqueue(conn, "disputes.events", subject, {"type": action, **data})


def on_charge_succeeded(conn, obj: dict) -> None:
    user = (obj.get("metadata") or {}).get("user_ref")
    if not user:
        raise DisputeError("charge has no user_ref metadata")
    amount = int(obj["amount"])
    wallet = f"user:{user}:wallet"
    _accounts(conn)
    ledger.ensure_account(conn, wallet, "liability")
    tid = ledger.transfer(conn, [(RECEIVABLE, "debit", amount), (wallet, "credit", amount)],
                          memo="card top-up captured", external_ref=obj["id"])
    conn.execute("INSERT INTO stripe_charges (charge_id, user_ref, amount_cents, transfer_id) "
                 "VALUES (%s, %s, %s, %s)", (obj["id"], user, amount, tid))
    _emit(conn, "card.topup_captured", obj["id"], {"user_ref": user, "amount_cents": amount})


def on_dispute_created(conn, obj: dict) -> None:
    charge = _one(conn, "SELECT charge_id FROM stripe_charges WHERE charge_id = %s", (obj["charge"],))
    if charge is None:
        raise DisputeError(f"unknown charge {obj['charge']}")
    amount, fee = int(obj["amount"]), _fee(obj)
    _accounts(conn)
    legs = [(HOLDING, "debit", amount), (RECEIVABLE, "credit", amount)]
    if fee:
        legs += [(FEES, "debit", fee), (RECEIVABLE, "credit", fee)]
    tid = ledger.transfer(conn, legs, memo="dispute opened", external_ref=obj["id"])
    conn.execute("INSERT INTO disputes (dispute_id, charge_id, amount_cents, fee_cents, opened_transfer_id) "
                 "VALUES (%s, %s, %s, %s, %s)", (obj["id"], obj["charge"], amount, fee, tid))
    _emit(conn, "dispute.opened", obj["id"],
          {"charge_id": obj["charge"], "amount_cents": amount, "fee_cents": fee})


def on_dispute_closed(conn, obj: dict) -> None:
    row = _one(conn, "SELECT amount_cents, status FROM disputes WHERE dispute_id = %s FOR UPDATE", (obj["id"],))
    if row is None:
        raise DisputeError(f"unknown dispute {obj['id']}")
    if row["status"] != "open":
        raise DisputeError(f"dispute {obj['id']} is already {row['status']}")
    amount, status = int(row["amount_cents"]), obj.get("status")
    if status == "won":
        legs = [(RECEIVABLE, "debit", amount), (HOLDING, "credit", amount)]
    elif status == "lost":
        legs = [(LOSSES, "debit", amount), (HOLDING, "credit", amount)]
    else:
        raise DisputeError(f"dispute {obj['id']} closed with unhandled status {status}")
    tid = ledger.transfer(conn, legs, memo=f"dispute {status}", external_ref=obj["id"])
    conn.execute("UPDATE disputes SET status = %s, closed_transfer_id = %s, closed_at = now() "
                 "WHERE dispute_id = %s", (status, tid, obj["id"]))
    _emit(conn, f"dispute.{status}", obj["id"], {"amount_cents": amount})


HANDLERS = {
    "charge.succeeded": on_charge_succeeded,
    "charge.dispute.created": on_dispute_created,
    "charge.dispute.closed": on_dispute_closed,
}


def handle_event(conn, event: dict) -> str:
    """Apply one verified Stripe event. Returns 'applied', 'duplicate' or 'ignored'."""
    row = _one(conn, "INSERT INTO stripe_events (event_id, type) VALUES (%s, %s) "
                     "ON CONFLICT (event_id) DO NOTHING RETURNING event_id", (event["id"], event["type"]))
    if row is None:
        return "duplicate"
    handler = HANDLERS.get(event["type"])
    if handler is None:
        return "ignored"
    handler(conn, event["data"]["object"])
    return "applied"
