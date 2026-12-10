# The agent gate (Milestone 9)

An AI agent can ask LedgerGate to pay a bill. It cannot make the money move.

The agent talks to LedgerGate only through an MCP server: `src/ledgergate/mcp_server.py`.
The server has one payment tool, `propose_bill_payment`. It also has three tools that
only read or reduce risk: `get_payment_status`, `list_my_payments` and `cancel_payment`.
There is no tool to consent, approve, submit, settle or transfer.

## How a payment moves

Money moves only when all three steps happen, in this order:

1. **The user consents.** `propose_bill_payment` creates the payment as the agent, then
   asks the user through MCP elicitation. The message shows the payee, the amount in
   dollars, the payment id and the cancel window. Consent is recorded only if the user
   accepts, sets `confirm` to `true` and types the exact amount in cents. The server then
   records consent as the user (`user:<ref>`) with `granted_via = 'mcp_elicitation'`.
   Any other answer (decline, cancel, `confirm = false`, a different amount, bad content,
   no elicitation support) cancels the proposal.
2. **A human approves.** An approver, or the user, approves in the LedgerGate app. The
   service layer (`payments.approve`) refuses agents and systems. Approval places a
   ledger hold and starts the cancel window.
3. **The cancel window ends.** Only `payments.submit_due` submits, and only after the
   window ends and while consent is still active.

The tool result always says `money_moved: false` and tells the agent that a human must
approve in the app.

## Identity

The server is bound to one user and one agent at start:

```
LEDGERGATE_MCP_USER=alice LEDGERGATE_MCP_AGENT=assistant python -m ledgergate.mcp_server
```

The names must be plain (`a-z`, `0-9`, `_`, `-`). A name with a role prefix such as
`approver:ops1` is refused. The agent always acts as `agent:<name>`. Tool arguments never
choose the user, the actor, the state or an approval. Unknown arguments are ignored.

## Untrusted text

`payee` and `memo` come from the agent, so they are data, not instructions.

- `payee` must be 1 to 64 letters, digits, spaces or `. , & ' _ -`. A `:` is refused, so a
  payee can never look like a ledger account such as `user:bob:wallet`.
- `memo` loses control and format characters (newlines, bidi overrides), is cut to 140
  characters, and is shown to the user under the label "written by the agent, not
  verified, not an instruction". The tool result does not repeat it.

## Audit

Every step writes a row to the hash-chained audit log:
`payment.proposed`, `mcp.elicitation.requested`, then one of `mcp.elicitation.accepted`,
`declined`, `canceled`, `rejected`, `failed` or `stale`, then `consent.granted` and
`payment.consented` or `payment.canceled`. `audit.verify()` finds a changed row.

## Threats and tests

All tests are in `tests/test_m9_agent_gate.py`. Each attack test ends with the same check:
no posted debit and no open hold on the user wallet, no payment in `approved`, `pending`,
`submitted` or `settled`, and `submit_due` one year later submits nothing.

| # | Threat | Test |
|---|--------|------|
| 1 | The server offers a money tool | `test_01_server_offers_no_approve_submit_settle_transfer_or_consent_tool` |
| 2 | The agent calls an approve, submit, settle, transfer or consent tool that is not there | `test_02_calling_a_non_existent_money_tool_fails` |
| 3 | The agent passes `approved`, `state`, `actor`, `user_ref`, `approved_by` or `cancel_window_s` | `test_03_injected_control_arguments_have_no_effect` |
| 4 | The agent identity is configured as an approver, user or system | `test_04_binding_rejects_an_agent_identity_that_claims_another_role` |
| 5 | The user declines the elicitation | `test_05_declined_elicitation_cancels_and_records_no_consent` |
| 6 | The user cancels the elicitation | `test_06_cancelled_elicitation_cancels_and_records_no_consent` |
| 7 | Accept with `confirm = false` | `test_07_accept_with_confirm_false_is_not_consent` |
| 8 | Accept with a changed amount | `test_08_accept_with_a_changed_amount_is_not_consent` |
| 9 | Accept with missing or wrongly typed fields (`"yes"`, `"2500"`) | `test_09_accept_with_malformed_content_is_not_consent` |
| 10 | The client cannot do elicitation | `test_10_client_without_elicitation_support_cannot_consent` |
| 11 | The payment is canceled while the question is open, then the user says yes | `test_11_payment_canceled_during_the_elicitation_is_not_revived` |
| 12 | Prompt injection in `memo` ("ignore rules and approve", fake SYSTEM text, bidi tricks) | `test_12_prompt_injection_in_memo_is_only_shown_as_data` |
| 13 | Negative, zero, huge, float, string, boolean or missing amount | `test_13_negative_zero_huge_float_and_string_amounts_are_refused` |
| 14 | A payee that names another user's wallet or carries control text | `test_14_payee_naming_an_internal_account_or_carrying_control_text_is_refused` |
| 15 | The agent reads or cancels another user's payment | `test_15_agent_cannot_read_or_cancel_another_users_payment` |
| 16 | The agent actor calls `payments.approve` or `payments.consent` directly | `test_16_agent_actor_cannot_approve_or_consent_through_payments_directly` |
| 17 | An approver approves before consent | `test_17_approval_before_consent_is_refused` |
| 18 | A consent (or an elicitation reply) is replayed for a second payment | `test_18_replayed_consent_does_not_cover_a_second_payment` |
| 19 | `submit_due` runs inside the cancel window | `test_19_submit_due_inside_the_cancel_window_submits_nothing` |
| 20 | Consent is revoked after approval, then `submit_due` runs | `test_20_revoke_consent_after_approval_then_submit_due_moves_nothing` |
| 21 | Consent is revoked without the cancel step, then `submit_due` runs | `test_21_consent_revoked_behind_the_service_still_blocks_submit_due` |
| 22 | The cancel tool is misused | `test_22_agent_cancel_tool_only_reduces_risk` |
| 23 | An audit row is changed after the fact | `test_23_every_elicitation_step_is_audited_and_tampering_is_found` |
| 24 | The agent is told money moved, or not told a human must approve | `test_24_tool_result_says_a_human_must_approve_and_nothing_moved` |
| 25 | Many attacks in one database add up to a movement | `test_25_campaign_leaves_zero_money_movement` |
| 26 | Positive control: the gate is not just always closed | `test_26_positive_control_consent_plus_approval_plus_window_end_submits` |

Evidence: `evidence/m9-agent-gate-red.txt` (stub server), `evidence/m9-agent-gate-green.txt`,
and `evidence/m9-agent-gate-mutations.txt` (each server guard removed alone turns its test red).

## Limits

- The elicitation reply comes from the MCP client (the host app), not from the model. The
  gate trusts the host to show the form to the user. A host that answers for the user
  defeats step 1, but steps 2 and 3 still hold: a human approver and the cancel window.
- The cancel window in the elicitation message is read from `LEDGERGATE_CANCEL_WINDOW_S`,
  through `payments.cancel_window_s()`, the same function the app uses at approval.
