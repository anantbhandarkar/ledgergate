"""Three-way reconciliation: ledger vs provider events (Plaid-shaped) vs bank file records.

Key: the payment rail_ref (the provider transfer id or the simulated ACH reference).
Each source gives, per rail_ref, the set of amounts it saw and one status
('pending', 'settled', 'returned', ...). Breaks go to the recon_exceptions queue:

- missing_in_ledger:   the bank or the provider knows a rail_ref the ledger does not
- missing_in_bank:     the ledger has it, no bank file carried it
- missing_in_provider: the ledger has it, the provider sent no event for it
- amount_mismatch:     the sources that have it disagree on the amount
- status_mismatch:     the sources that have it disagree on the status
- duplicate:           one source reports the same settlement or return twice

A run is idempotent: an open exception with the same (rail_ref, type) is not added again.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from psycopg.types.json import Jsonb

RECON_LOCK = 0x4C47_5245_434F  # one recon run at a time ('LGRECO')

PROVIDER_STATUS = {"pending": "pending", "posted": "pending", "settled": "settled",
                   "funds_available": "settled", "returned": "returned", "failed": "returned",
                   "cancelled": "canceled"}


def _ledger(conn) -> dict[str, dict]:
    rows = conn.execute(
        """SELECT p.id, p.rail_ref, p.state,
                  (SELECT sum(e.amount_cents) FROM entries e
                    WHERE e.transfer_id = p.hold_transfer_id AND e.side = 'debit') AS amount,
                  (SELECT t.kind FROM transfers t WHERE t.pending_id = p.hold_transfer_id) AS resolution,
                  EXISTS (SELECT 1 FROM transfers r JOIN transfers po ON r.reverses_id = po.id
                           WHERE po.pending_id = p.hold_transfer_id) AS reversed
           FROM payments p WHERE p.rail_ref IS NOT NULL AND p.hold_transfer_id IS NOT NULL""").fetchall()
    out = {}
    for r in rows:
        if r["resolution"] is None:
            status = "pending"
        elif r["resolution"] == "post":
            status = ("reversed" if r["state"] == "reversed" else "returned") if r["reversed"] else "settled"
        else:  # void: the hold was released
            status = "returned" if r["state"] == "returned" else r["state"]
        out[r["rail_ref"]] = {"amounts": {int(r["amount"])}, "status": status, "payment_id": r["id"],
                              "duplicate": False}
    return out


def _bank(conn) -> dict[str, dict]:
    by_ref: dict[str, list[dict]] = defaultdict(list)
    for r in conn.execute("SELECT * FROM bank_records ORDER BY id"):
        by_ref[r["rail_ref"]].append(r)
    out = {}
    for ref, recs in by_ref.items():
        entries = [r for r in recs if r["kind"] == "entry"]
        settled = defaultdict(int)
        returned = defaultdict(int)
        for r in recs:
            if r["kind"] == "settlement":
                settled[r["trace_number"]] += 1
            elif r["kind"] == "return":
                returned[r["original_trace"]] += 1
        if entries:
            latest = max(entries, key=lambda r: (r["presentment"] or 0, r["id"]))["trace_number"]
            status = "returned" if returned[latest] else "settled" if settled[latest] else "pending"
        else:
            status = "returned" if returned else "settled" if settled else "pending"
        out[ref] = {"amounts": {r["amount_cents"] for r in recs}, "status": status,
                    "duplicate": any(n > 1 for n in [*settled.values(), *returned.values()])}
    return out


def _provider(conn) -> dict[str, dict]:
    by_ref: dict[str, list[dict]] = defaultdict(list)
    for r in conn.execute("SELECT * FROM provider_events ORDER BY provider, event_id"):
        by_ref[r["rail_ref"]].append(r)
    out = {}
    for ref, evs in by_ref.items():
        counts = defaultdict(int)
        for e in evs:
            counts[e["event_type"]] += 1
        out[ref] = {"amounts": {e["amount_cents"] for e in evs},
                    "status": PROVIDER_STATUS.get(evs[-1]["event_type"], evs[-1]["event_type"]),
                    "duplicate": counts["settled"] > 1 or counts["returned"] > 1}
    return out


def find_breaks(conn) -> list[tuple[str, str, dict]]:
    """Return (rail_ref, type, details) for every break. Pure read."""
    sources = {"ledger": _ledger(conn), "bank": _bank(conn), "provider": _provider(conn)}
    breaks = []
    for ref in sorted(set().union(*sources.values())):
        have = {name: s[ref] for name, s in sources.items() if ref in s}
        details = {name: {"amounts": sorted(v["amounts"]), "status": v["status"]} for name, v in have.items()}
        if "ledger" not in have:
            breaks.append((ref, "missing_in_ledger", details))
            continue
        for name in ("bank", "provider"):
            if name not in have:
                breaks.append((ref, f"missing_in_{name}", details))
        if any(v["duplicate"] for v in have.values()):
            breaks.append((ref, "duplicate", details))
        if len(set().union(*(v["amounts"] for v in have.values()))) > 1:
            breaks.append((ref, "amount_mismatch", details))
        if len({v["status"] for v in have.values()}) > 1:
            breaks.append((ref, "status_mismatch", details))
    return breaks


def run(conn, *, now: datetime | None = None) -> dict:
    """Run one reconciliation in the caller's transaction. Returns {run_id, found, new}."""
    now = now or datetime.now(timezone.utc)
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (RECON_LOCK,))
    run_id = conn.execute("INSERT INTO recon_runs (started_at) VALUES (%s) RETURNING id", (now,)).fetchone()["id"]
    breaks = find_breaks(conn)
    new = 0
    for ref, kind, details in breaks:
        row = conn.execute(
            """INSERT INTO recon_exceptions (rail_ref, type, details, first_run_id, last_run_id)
               VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (rail_ref, type) WHERE status = 'open'
               DO UPDATE SET last_run_id = EXCLUDED.last_run_id, details = EXCLUDED.details
               RETURNING (xmax = 0) AS inserted""",
            (ref, kind, Jsonb(details), run_id, run_id)).fetchone()
        new += bool(row["inserted"])
    conn.execute("UPDATE recon_runs SET finished_at = now(), found = %s, new = %s WHERE id = %s",
                 (len(breaks), new, run_id))
    return {"run_id": run_id, "found": len(breaks), "new": new}


def open_exceptions(conn, *, limit: int = 500) -> list[dict]:
    return [dict(r) for r in conn.execute(
        """SELECT id, rail_ref, type, details, status, first_run_id, last_run_id, created_at
           FROM recon_exceptions WHERE status = 'open' ORDER BY id LIMIT %s""", (limit,))]
