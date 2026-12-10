# LedgerGate

A learning project about how money moves. It is a payday-to-bill payment rail with a
double-entry ledger, idempotent APIs, an outbox over Kafka, a simulated ACH bank,
three-way reconciliation, card disputes, and an AI agent that can only *propose* a payment.

**Picture-first tutorial:** https://ledgergate-tutorial.pages.dev (source in [`docs/tutorial/`](docs/tutorial/)).

> **Sandboxes and test data only.** No real money, no real bank data, no live keys.
> This is not a production system and has never run in production.

## What this proves

Each row names the test that proves it. Each milestone test failed first (RED) and then
passed (GREEN). The runs are saved in [`evidence/`](evidence/).

| Concept | What the code does | Proof (test) |
|---|---|---|
| Ledger | Append-only accounts, transfers and entries in PostgreSQL. The database rejects an unbalanced transfer and any UPDATE, DELETE or TRUNCATE. Two-phase holds (pending, then post or void once). | `test_m1_ledger.py`: 10,000 random transfers, debits = credits |
| Idempotency | `Idempotency-Key` header. Same key replays the saved response. Same key with a new body returns 422. Keys are scoped per caller. | `test_m2_idempotency.py`: 50 parallel requests, 1 payment. A mutation without the guard fails it. |
| Transaction processing | State machine: proposed, consented, approved, pending, submitted, settled, returned, reversed, canceled, expired. | `test_m4_state_machine.py` |
| Retries | Transactional outbox, relay to Kafka (Redpanda), idempotent consumer (inbox table), backoff with full jitter, dead-letter topic. | `test_m4_outbox.py`: relay killed mid-publish, each event applies once |
| Money movement | Simulated ODFI bank that writes NACHA files (validated by moov-io/ach). Plaid Transfer sandbox client. | `test_m5_rails.py` |
| ACH returns | R01 and R09 re-presented at most twice. R02, R03, R04, R10, R29 never retried. Return before settlement voids the hold. Return after settlement writes a reversing entry. | `test_m5_rails.py`: R01 and R02 end in `returned` with the right ledger effect |
| Settlement | A hold is posted only when the settlement file arrives. It is voided on timeout. | `test_m5_rails.py` |
| Reconciliation | Three-way match of ledger, provider events and bank file. Breaks go to an exceptions queue. Re-runs add nothing. | `test_m7_reconciliation.py`: 5 seeded breaks, 5 found, 0 false alarms |
| Regulated-product controls | Unauthorized-return-rate dashboard against the Nacha 0.5% threshold (plus 3% administrative and 15% overall). Consent records. Immutable ledger. | `test_m7_reconciliation.py` |
| Disputes | Stripe test-mode dispute webhooks (signature checked). Funds move to a holding account, then release (won) or write off (lost). | `test_m8_disputes.py`: holding account ends at zero |
| Consent | MCP elicitation plus consent rows. Revoking consent cancels pending payments and voids holds. | `test_m4_state_machine.py`, `test_m9_agent_gate.py` |
| Stop or reverse | Cancel window before submit. After submit, only a reversing ledger entry. Hash-chained audit log finds tampering. | `test_m4_state_machine.py` |
| Agent gate | MCP server with one payment tool, `propose_bill_payment`. No tool can consent, approve or submit. | `test_m9_agent_gate.py`: 25 red-team attacks, 0 money moves, plus 1 positive control. See [docs/agent-gate.md](docs/agent-gate.md). |
| Lead time | DORA lead time and change fail rate per PR, agent-written vs human-written. | `test_m11_dora.py`, `.github/workflows/dora.yml` |

## How it fits together

```
 agent ──MCP──> propose_bill_payment ──> payments (proposed)
 user  ──elicitation──> consent ──> approver (app) ──> hold + cancel window
 scheduler ──> submit_due ──> simulated bank / Plaid sandbox ──> settlement or return file
 every state change ──> payment_events + audit_log (hash chain) + outbox ──> Kafka ──> consumers
 reconcile: ledger x provider events x bank file ──> exceptions queue
```

Main files:

| File | Role |
|---|---|
| `src/ledgergate/sql/001_ledger.sql` | Ledger tables and the database rules that keep the books balanced |
| `src/ledgergate/ledger.py` | transfer, hold, post, void, reverse, balance |
| `src/ledgergate/payments.py` | The state machine and who may do what |
| `src/ledgergate/idempotency.py` | Idempotency-Key handling |
| `src/ledgergate/outbox.py` | Relay, idempotent consumer, retries, dead-letter topic |
| `src/ledgergate/rails/` | NACHA writer and parser, simulated bank, Plaid sandbox client, return-code retry policy |
| `src/ledgergate/reconcile.py` | Three-way reconciliation |
| `src/ledgergate/disputes.py` | Stripe dispute handling |
| `src/ledgergate/mcp_server.py` | The agent-facing MCP server |
| `src/ledgergate/dora.py` | DORA metrics |

## Run it

You need Docker and [uv](https://docs.astral.sh/uv/).

```bash
docker compose up -d --wait
```

```bash
uv sync
```

```bash
uv run pytest -q -ra
```

The live sandbox tests skip unless you set test keys in your environment:
`PLAID_CLIENT_ID` and `PLAID_SECRET` (Plaid sandbox), and `STRIPE_SECRET_KEY`
(must start with `sk_test_`). The code refuses any Plaid host other than
`sandbox.plaid.com` and any Stripe key that is not a test key.

DORA report for this checkout:

```bash
uv run python scripts/dora_report.py --local
```

## Known limits

- One small project. The DORA numbers describe this repo only.
- The settlement file is a simple CSV, not a real bank report format.
- An R01 that arrives after settlement is final. Re-presenting after settlement needs a new hold.
- The consent answer comes from the MCP client. A client that answers for the user gets past
  consent, but human approval and the cancel window still hold.
- The outbox consumer retries in-process, so one bad message stalls its partition during backoff.
- Audit appends are serialized with one advisory lock. That is simple and slow at scale.

## References

- Stripe idempotent requests: https://docs.stripe.com/api/idempotent_requests
- TigerBeetle two-phase transfers: https://docs.tigerbeetle.com/coding/two-phase-transfers/
- Plaid Transfer sandbox: https://plaid.com/docs/transfer/sandbox/
- moov-io/ach: https://moov-io.github.io/ach/
- Stripe disputes: https://docs.stripe.com/disputes/how-disputes-work
- Transactional outbox: https://microservices.io/patterns/data/transactional-outbox.html
- MCP elicitation: https://modelcontextprotocol.io/specification/2025-06-18/client/elicitation
- DORA metrics: https://dora.dev/guides/dora-metrics/

## Tutorial site

The tutorial page is built by `node docs/tutorial/build.mjs` (Node 20+, no dependencies). It writes
`docs/tutorial/index.html` and `docs/tutorial/_headers` (security headers for Cloudflare Pages).
CI rebuilds it and fails if the committed copy is out of date. It is hosted on Cloudflare Pages.

## License

MIT. See [LICENSE](LICENSE).
