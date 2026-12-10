"""A simulated ODFI bank for the ACH rail. Test data only.

Cycle:
1. originate(now): payments in 'submitted' (and due re-presentments) go out in a NACHA file.
2. bank_cycle(now): the bank answers with a settlement file (CSV) and a return file (NACHA).
   A test scenario map decides each answer: payment_id -> 'R01' | Outcome | [per-presentment outcomes].
3. ingest(kind, body, now): the files arrive. A settlement line posts the hold. A return line
   either schedules a re-presentment (retry policy) or marks the payment returned.
4. expire_overdue(now, timeout): no answer before the timeout voids the hold ('expired').

Every bank file and line is stored append-only (bank_files, bank_records). Ingesting the same
file body twice is a no-op.

Each bill payment is originated as a PPD debit (27) against the user's linked test account, so that
return codes and the unauthorized-return rate apply. Routing numbers are public test numbers and
account numbers are fictitious.
"""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ledgergate import payments
from ledgergate.payments import Actor
from ledgergate.rails import nacha, retry

BANK = Actor("system:bank")
ODFI_ROUTING = "121042882"   # our (simulated) bank, test routing number
RDFI_ROUTING = "231380104"   # the receiver's bank, test routing number
DEFAULT_TIMEOUT = timedelta(days=4)
SETTLEMENT_HEADER = ["trace_number", "amount_cents", "settlement_date"]


@dataclass(frozen=True)
class Outcome:
    """What the bank does with one presentment. code=None settles."""

    code: str | None = None
    after_settlement: bool = False   # settle first, return on the next cycle
    respond: bool = True             # False: the bank never answers (timeout)

    @classmethod
    def silent(cls) -> "Outcome":
        return cls(None, respond=False)


def _norm(v) -> list[Outcome]:
    if isinstance(v, list):
        return [o for x in v for o in _norm(x)] or [Outcome()]
    if isinstance(v, Outcome):
        return [v]
    return [Outcome(v)]


def _sha(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()


def _account(payment_id: int) -> str:
    return f"TEST{payment_id:08d}"  # fictitious


class SimBank:
    def __init__(self, conn, scenario: dict | None = None, *, odfi_routing: str = ODFI_ROUTING,
                 rdfi_routing: str = RDFI_ROUTING, rail: str = "ach_sim"):
        if not (nacha.valid_routing(odfi_routing) and nacha.valid_routing(rdfi_routing)):
            raise ValueError("routing numbers must be valid 9-digit test numbers")
        self.conn = conn
        self.scenario = {pid: _norm(v) for pid, v in (scenario or {}).items()}
        self.odfi, self.rdfi, self.rail = odfi_routing, rdfi_routing, rail

    # ---- helpers --------------------------------------------------------------------------

    def outcome(self, payment_id: int, presentment: int) -> Outcome:
        seq = self.scenario.get(payment_id, [Outcome()])
        return seq[min(presentment, len(seq)) - 1]

    def _trace(self, routing: str) -> str:
        n = self.conn.execute("SELECT nextval('ach_trace_seq') AS n").fetchone()["n"]
        return routing[:8] + f"{n % 10**7:07d}"

    def _file(self, direction: str, kind: str, body: str, now: datetime) -> int:
        return self.conn.execute(
            "INSERT INTO bank_files (direction, kind, body, sha256, created_at) VALUES (%s,%s,%s,%s,%s) RETURNING id",
            (direction, kind, body, _sha(body), now)).fetchone()["id"]

    def _record(self, file_id: int, kind: str, now: datetime, **f) -> None:
        cols = ["file_id", "kind", "recorded_at", *f]
        self.conn.execute(
            f"INSERT INTO bank_records ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
            (file_id, kind, now, *f.values()))

    def _batch(self, odfi8: str, description: str, now: datetime, entries: list[nacha.Entry]) -> nacha.Batch:
        return nacha.Batch(company_name="LEDGERGATE", company_id="LEDGERGATE", sec_code="PPD",
                           entry_description=description, effective_date=now.date(), odfi=odfi8,
                           batch_number=1, entries=entries)

    # ---- 1. origination ---------------------------------------------------------------------

    def _due(self, now: datetime) -> list[tuple[dict, int]]:
        """Submitted payments to present now, with their presentment number."""
        out = []
        rows = self.conn.execute(
            "SELECT * FROM payments WHERE state = 'submitted' ORDER BY id FOR UPDATE SKIP LOCKED").fetchall()
        for p in rows:
            done = self.conn.execute(
                "SELECT coalesce(max(presentment), 0) AS n FROM bank_records WHERE kind='entry' AND payment_id=%s",
                (p["id"],)).fetchone()["n"]
            if done == 0:
                out.append((dict(p), 1))
                continue
            r = self.conn.execute(
                """UPDATE retry_attempts SET status = 'presented'
                   WHERE payment_id = %s AND representment = %s AND status = 'scheduled' AND next_attempt_at <= %s
                   RETURNING id""", (p["id"], done, now)).fetchone()
            if r is not None:
                out.append((dict(p), done + 1))
        return out

    def originate(self, now: datetime | None = None) -> str | None:
        now = now or datetime.now(timezone.utc)
        due = self._due(now)
        if not due:
            return None
        entries, rows = [], []
        for p, presentment in due:
            rail_ref = p["rail_ref"]
            if rail_ref is None:
                rail_ref = f"ACH-{p['id']}"
                payments.set_rail(self.conn, p["id"], self.rail, rail_ref)
            trace = self._trace(self.odfi)
            entries.append(nacha.Entry("27", self.rdfi, _account(p["id"]), p["amount_cents"], f"LG{p['id']}",
                                       "TEST USER", trace))
            rows.append(dict(payment_id=p["id"], rail_ref=rail_ref, trace_number=trace, presentment=presentment,
                             transaction_code="27", amount_cents=p["amount_cents"]))
        body = nacha.write(nacha.NachaFile(
            destination=self.rdfi, origin=self.odfi, destination_name="SIM RDFI", origin_name="LEDGERGATE SIM ODFI",
            created=now.replace(tzinfo=None), batches=[self._batch(self.odfi[:8], "BILLPAY", now, entries)]))
        fid = self._file("outbound", "origination", body, now)
        for r in rows:
            self._record(fid, "entry", now, **r)
        return body

    # ---- 2. the bank answers ----------------------------------------------------------------

    def bank_cycle(self, now: datetime | None = None) -> list[tuple[str, str]]:
        now = now or datetime.now(timezone.utc)
        rows = self.conn.execute(
            """SELECT e.*,
                      EXISTS (SELECT 1 FROM bank_records s WHERE s.kind='settlement' AND s.trace_number=e.trace_number)
                          AS settled,
                      EXISTS (SELECT 1 FROM bank_records r WHERE r.kind='return' AND r.original_trace=e.trace_number)
                          AS returned
               FROM bank_records e WHERE e.kind = 'entry' AND e.payment_id IS NOT NULL ORDER BY e.id""").fetchall()
        settle, ret = [], []
        for e in rows:
            if e["returned"]:
                continue
            o = self.outcome(e["payment_id"], e["presentment"])
            if not o.respond:
                continue
            if not e["settled"] and (o.code is None or o.after_settlement):
                settle.append(e)
            elif o.code and (e["settled"] or not o.after_settlement):
                ret.append((e, o.code))
        files = []
        if settle:
            buf = io.StringIO()
            w = csv.writer(buf, lineterminator="\n")
            w.writerow(SETTLEMENT_HEADER)
            for e in settle:
                w.writerow([e["trace_number"], e["amount_cents"], now.date().isoformat()])
            files.append(("settlement", buf.getvalue()))
        if ret:
            entries = [nacha.Entry("26", self.odfi, _account(e["payment_id"]), e["amount_cents"],
                                   f"LG{e['payment_id']}", "TEST USER", self._trace(self.rdfi),
                                   addenda=[nacha.ReturnAddenda(code, e["trace_number"], self.rdfi[:8])])
                       for e, code in ret]
            files.append(("return", nacha.write(nacha.NachaFile(
                destination=self.odfi, origin=self.rdfi, destination_name="LEDGERGATE SIM ODFI",
                origin_name="SIM RDFI", created=now.replace(tzinfo=None),
                batches=[self._batch(self.rdfi[:8], "RETURN", now, entries)]))))
        return files

    # ---- 3. files arrive --------------------------------------------------------------------

    def ingest(self, kind: str, body: str, now: datetime | None = None) -> list[dict]:
        """Apply a settlement or return file. Returns the payment rows it changed."""
        now = now or datetime.now(timezone.utc)
        if kind not in ("settlement", "return"):
            raise ValueError(f"unknown inbound file kind {kind}")
        seen = self.conn.execute("SELECT 1 FROM bank_files WHERE direction='inbound' AND kind=%s AND sha256=%s",
                                 (kind, _sha(body))).fetchone()
        if seen is not None:
            return []
        fid = self._file("inbound", kind, body, now)
        return self._settlements(fid, body, now) if kind == "settlement" else self._returns(fid, body, now)

    def _entry(self, trace: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM bank_records WHERE kind='entry' AND trace_number=%s",
                                (trace,)).fetchone()
        return dict(row) if row else None

    def _latest_presentment(self, payment_id: int) -> int:
        return self.conn.execute(
            "SELECT max(presentment) AS n FROM bank_records WHERE kind='entry' AND payment_id=%s",
            (payment_id,)).fetchone()["n"]

    def _settlements(self, fid: int, body: str, now: datetime) -> list[dict]:
        changed = []
        reader = csv.DictReader(io.StringIO(body))
        if reader.fieldnames != SETTLEMENT_HEADER:
            raise ValueError("settlement file has an unexpected header")
        for line in reader:
            trace, cents = line["trace_number"], int(line["amount_cents"])
            e = self._entry(trace)
            self._record(fid, "settlement", now, payment_id=e and e["payment_id"],
                         rail_ref=e["rail_ref"] if e else f"trace:{trace}", trace_number=trace, amount_cents=cents)
            if e is None or e["payment_id"] is None:
                continue
            p = payments.get(self.conn, e["payment_id"], lock=True)
            if p["state"] == "submitted" and e["presentment"] == self._latest_presentment(p["id"]):
                changed.append(payments.settle(self.conn, BANK, p["id"]))
        return changed

    def _returns(self, fid: int, body: str, now: datetime) -> list[dict]:
        changed = []
        for b in nacha.parse(body).batches:
            for r in b.entries:
                ra = next((a for a in r.addenda if isinstance(a, nacha.ReturnAddenda)), None)
                if ra is None:
                    raise ValueError(f"return entry {r.trace_number} has no 99 addenda")
                e = self._entry(ra.original_trace)
                self._record(fid, "return", now, payment_id=e and e["payment_id"],
                             rail_ref=e["rail_ref"] if e else f"trace:{ra.original_trace}",
                             trace_number=r.trace_number, original_trace=ra.original_trace,
                             transaction_code=r.transaction_code, amount_cents=r.amount_cents,
                             return_code=ra.return_code)
                if e is None or e["payment_id"] is None:
                    continue
                changed += self._apply_return(e, ra.return_code, now)
        return changed

    def _apply_return(self, e: dict, code: str, now: datetime) -> list[dict]:
        p = payments.get(self.conn, e["payment_id"], lock=True)
        if e["presentment"] != self._latest_presentment(p["id"]):
            return []  # a late return for an older presentment changes nothing
        if p["state"] == "submitted":
            d = retry.decide(code, representments_done=e["presentment"] - 1)
            if d.retry:
                # The hold stays in place; the entry is re-presented after the backoff.
                self.conn.execute(
                    """INSERT INTO retry_attempts (payment_id, representment, return_code, next_attempt_at)
                       VALUES (%s, %s, %s, %s) ON CONFLICT (payment_id, representment) DO NOTHING""",
                    (p["id"], e["presentment"], code, now + d.delay))
                return []
            return [payments.mark_returned(self.conn, BANK, p["id"], code)]
        if p["state"] == "settled":
            # The hold is already posted. This model does not re-present after settlement:
            # the return is final and writes a reversing entry.
            return [payments.mark_returned(self.conn, BANK, p["id"], code)]
        return []

    # ---- convenience ------------------------------------------------------------------------

    def run_cycle(self, now: datetime | None = None) -> dict:
        now = now or datetime.now(timezone.utc)
        out = self.originate(now)
        changed = []
        for kind, body in self.bank_cycle(now):
            changed += self.ingest(kind, body, now)
        return {"originated": out is not None, "changed": [p["id"] for p in changed]}

    # ---- 4. timeout -------------------------------------------------------------------------

    def expire_overdue(self, now: datetime | None = None, *, timeout: timedelta = DEFAULT_TIMEOUT) -> list[dict]:
        """Submitted payments with no bank answer since their last presentment: void the hold."""
        now = now or datetime.now(timezone.utc)
        rows = self.conn.execute(
            """SELECT p.id FROM payments p
               WHERE p.state = 'submitted'
                 AND NOT EXISTS (SELECT 1 FROM retry_attempts r WHERE r.payment_id = p.id AND r.status = 'scheduled')
                 AND (SELECT max(b.recorded_at) FROM bank_records b
                      WHERE b.kind = 'entry' AND b.payment_id = p.id) <= %s
               ORDER BY p.id""", (now - timeout,)).fetchall()
        return [payments.expire(self.conn, BANK, r["id"]) for r in rows]
