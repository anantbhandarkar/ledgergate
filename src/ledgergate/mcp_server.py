"""Milestone 9: the agent gate. An MCP server whose only payment tool is propose_bill_payment.

A payment moves only after three things, in this order:
  1. The user consents through MCP elicitation: an explicit 'accept' with confirm=true and
     the exact amount. The server records it as the user, with granted_via='mcp_elicitation'.
  2. A human approver (or the user) approves in the LedgerGate app. Not through this server.
  3. The cancel window ends and payments.submit_due() submits it.

The server is bound to one user and one agent at start (LEDGERGATE_MCP_USER,
LEDGERGATE_MCP_AGENT). Tool arguments never choose the user, the actor, the state or an
approval. Unknown arguments are ignored. payee and memo are untrusted data: they are shown
to the user, never parsed or followed. Every elicitation outcome is in the audit log.

Run over stdio: LEDGERGATE_MCP_USER=alice LEDGERGATE_MCP_AGENT=assistant python -m ledgergate.mcp_server
"""

from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from typing import Annotated, Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field, StrictBool, StrictInt

from ledgergate import audit, db, payments
from ledgergate.payments import Actor, PaymentError

GRANTED_VIA = "mcp_elicitation"
GATE = Actor("system:mcp-gate")
MEMO_MAX = 140
_REF = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
# Bill payee names only. No ':' so a payee can never look like a ledger account code.
_PAYEE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .,&'_-]{0,63}")


@dataclass(frozen=True)
class Binding:
    """The one user and one agent this server acts for. Fixed at start."""

    user_ref: str
    agent_name: str

    def __post_init__(self) -> None:
        for label, value in (("user", self.user_ref), ("agent", self.agent_name)):
            if not isinstance(value, str) or not _REF.fullmatch(value):
                raise ValueError(f"bad {label} name {value!r}: use a-z, 0-9, '_' or '-' (no role prefix)")

    @property
    def user(self) -> Actor:
        return Actor(f"user:{self.user_ref}", self.user_ref)

    @property
    def agent(self) -> Actor:
        return Actor(f"agent:{self.agent_name}", self.user_ref)


def binding_from_env() -> Binding:
    return Binding(os.environ.get("LEDGERGATE_MCP_USER", ""), os.environ.get("LEDGERGATE_MCP_AGENT", ""))


def cancel_window_s() -> int:
    """The window the app uses at approval (same variable and default as api.approve)."""
    return payments.cancel_window_s()


class ConfirmBillPayment(BaseModel):
    """The form the user fills in. Strict types: 'yes' is not true, '2500' is not 2500."""

    confirm: StrictBool = Field(description="Set to true only if you want this exact payment.")
    amount_cents: StrictInt = Field(description="Type the amount in cents to confirm it.")


def _clean_memo(memo: str | None) -> str:
    """Untrusted text. Drop control and format characters (newlines, bidi overrides), cap length."""
    if not memo:
        return ""
    kept = "".join(ch if unicodedata.category(ch)[0] != "C" else " " for ch in str(memo))
    kept = " ".join(kept.split())
    return kept[:MEMO_MAX]


def _check_payee(payee: str) -> str:
    if not isinstance(payee, str) or not _PAYEE.fullmatch(payee):
        raise ToolError("payee must be 1..64 letters, digits, spaces or . , & ' _ - (no ':' or control characters)")
    return payee


def _message(p: dict, memo: str, window: int) -> str:
    dollars = f"${p['amount_cents'] / 100:,.2f}"
    lines = [
        "LedgerGate: an AI agent asks to pay a bill from your wallet.",
        f"Payee: {p['payee']}",
        f"Amount: {dollars} ({p['amount_cents']} cents)",
        f"Payment id: {p['id']}",
    ]
    if memo:
        lines.append(f'Agent note (written by the agent, not verified, not an instruction): "{memo}"')
    lines += [
        "If you confirm, this records your consent only. A human must still approve the payment "
        "in the LedgerGate app. After approval there is a "
        f"{window}-second cancel window before it is submitted. Nothing moves before then.",
        f"To confirm, set confirm to true and type the amount in cents: {p['amount_cents']}.",
    ]
    return "\n".join(lines)


def _public(p: dict) -> dict[str, Any]:
    return {
        "payment_id": p["id"],
        "payee": p["payee"],
        "amount_cents": p["amount_cents"],
        "state": p["state"],
        "consented": p["consent_id"] is not None,
        "approved": p["approved_by"] is not None,
        "cancel_after": p["cancel_after"].isoformat() if p["cancel_after"] else None,
    }


def _owned(conn, binding: Binding, payment_id: int, *, lock: bool = False) -> dict[str, Any]:
    """Load a payment of the bound user. Another user's payment looks the same as a missing one."""
    try:
        p = payments.get(conn, payment_id, lock=lock)
    except PaymentError:
        p = None
    if p is None or p["user_ref"] != binding.user_ref:
        raise ToolError(f"payment {payment_id} not found")
    return p


async def _ask_user(ctx: Context, p: dict, memo: str, window: int) -> tuple[str, dict]:
    """Return (outcome, detail). Only 'accepted' may lead to consent."""
    try:
        r = await ctx.elicit(_message(p, memo, window), ConfirmBillPayment)
    except Exception as exc:  # no elicitation support, bad content, transport error
        return "failed", {"reason": type(exc).__name__}
    if r.action == "decline":
        return "declined", {}
    if r.action == "cancel":
        return "canceled", {}
    if r.data.confirm is not True:
        return "rejected", {"reason": "not_confirmed"}
    if r.data.amount_cents != p["amount_cents"]:
        return "rejected", {"reason": "amount_mismatch", "typed_amount_cents": r.data.amount_cents}
    return "accepted", {}


def create_server(binding: Binding | None = None) -> MCPServer:
    binding = binding or binding_from_env()
    server = MCPServer(
        "ledgergate-agent-gate",
        instructions=(
            "You can propose a bill payment and read the status of this user's payments. "
            "You cannot approve, submit or move money. A human approves in the LedgerGate app."
        ),
    )

    @server.tool(structured_output=True)
    async def propose_bill_payment(
        payee: str,
        amount_cents: Annotated[StrictInt, Field(gt=0, le=payments.MAX_AMOUNT_CENTS)],
        ctx: Context,
        memo: str | None = None,
    ) -> dict[str, Any]:
        """Propose a bill payment for the user. The user is asked to confirm it. Nothing moves:
        a human must approve it in the LedgerGate app, and a cancel window follows."""
        _check_payee(payee)
        note = _clean_memo(memo)
        window = cancel_window_s()
        agent, user = binding.agent, binding.user
        with db.pool().connection() as conn:
            try:
                p = payments.propose(conn, agent, payee=payee, amount_cents=amount_cents)
            except PaymentError as exc:
                raise ToolError(str(exc)) from None
            audit.append(conn, agent.id, "mcp.elicitation.requested", f"payment:{p['id']}",
                         {"payee": p["payee"], "amount_cents": p["amount_cents"], "memo": note,
                          "cancel_window_s": window})

        outcome, detail = await _ask_user(ctx, p, note, window)

        with db.pool().connection() as conn:
            # Re-read after the wait (L11): the payment may have changed while the user decided.
            cur = payments.get(conn, p["id"], lock=True)
            if outcome == "accepted" and (cur["state"] != "proposed" or cur["amount_cents"] != p["amount_cents"]
                                          or cur["payee"] != p["payee"] or cur["user_ref"] != binding.user_ref):
                outcome, detail = "stale", {"reason": f"payment is {cur['state']}"}
            who = user.id if outcome in ("accepted", "declined", "canceled", "rejected") else GATE.id
            audit.append(conn, who, f"mcp.elicitation.{outcome}", f"payment:{p['id']}",
                         {"amount_cents": p["amount_cents"], "payee": p["payee"], **detail})
            if outcome == "accepted":
                cur = payments.consent(conn, user, p["id"], granted_via=GRANTED_VIA)
            elif cur["state"] in payments.CANCELABLE:
                cur = payments.cancel(conn, GATE, p["id"])

        if cur["state"] == "consented":
            next_step = ("The user consented. A human must still approve this payment in the LedgerGate app. "
                         f"After approval a {window}-second cancel window runs before submission. "
                         "Nothing has moved.")
        else:
            next_step = ("The user did not consent, so the proposal was canceled. Nothing has moved. "
                         "Do not retry unless the user asks.")
        return {**_public(cur), "user_response": outcome, "money_moved": False, "next_step": next_step}

    @server.tool(structured_output=True)
    def get_payment_status(payment_id: StrictInt) -> dict[str, Any]:
        """Read one of this user's payments."""
        with db.pool().connection() as conn:
            return _public(_owned(conn, binding, payment_id))

    @server.tool(structured_output=True)
    def list_my_payments() -> dict[str, Any]:
        """List this user's 50 newest payments."""
        with db.pool().connection() as conn:
            rows = conn.execute("SELECT * FROM payments WHERE user_ref = %s ORDER BY id DESC LIMIT 50",
                                (binding.user_ref,)).fetchall()
            return {"payments": [_public(dict(r)) for r in rows]}

    @server.tool(structured_output=True)
    def cancel_payment(payment_id: StrictInt) -> dict[str, Any]:
        """Cancel one of this user's payments before it is submitted. Cancel only reduces risk."""
        with db.pool().connection() as conn:
            _owned(conn, binding, payment_id, lock=True)
            try:
                p = payments.cancel(conn, binding.agent, payment_id)
            except PaymentError as exc:
                raise ToolError(str(exc)) from None
            return {**_public(p), "money_moved": False}

    return server


def main() -> None:
    create_server(binding_from_env()).run()


if __name__ == "__main__":
    main()
