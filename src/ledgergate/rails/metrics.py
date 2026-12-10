"""ACH return-rate dashboard numbers (Nacha thresholds), from the bank records.

Rates are returns in the window divided by forward debit entries in the window (default 60 days).
- unauthorized (R05, R07, R10, R11, R29, R51): Nacha threshold 0.5%
- administrative (R02, R03, R04): 3%
- overall (all return codes): 15%
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

UNAUTHORIZED = ("R05", "R07", "R10", "R11", "R29", "R51")
ADMINISTRATIVE = ("R02", "R03", "R04")
THRESHOLDS = {"unauthorized": 0.005, "administrative": 0.03, "overall": 0.15}
DEBIT_CODES = ("27", "37", "28", "38")  # forward debit entries (checking, savings, incl. prenotes)


def return_rates(conn, *, now: datetime | None = None, days: int = 60) -> dict:
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    entries = conn.execute(
        """SELECT count(*) AS n FROM bank_records
           WHERE kind = 'entry' AND transaction_code = ANY(%s) AND recorded_at > %s AND recorded_at <= %s""",
        (list(DEBIT_CODES), since, now),
    ).fetchone()["n"]
    by_code = {r["return_code"]: r["n"] for r in conn.execute(
        """SELECT return_code, count(*) AS n FROM bank_records
           WHERE kind = 'return' AND recorded_at > %s AND recorded_at <= %s GROUP BY return_code""",
        (since, now),
    )}
    groups = {"unauthorized": UNAUTHORIZED, "administrative": ADMINISTRATIVE, "overall": None}
    out: dict = {"window_days": days, "as_of": now.isoformat(), "debit_entries": entries}
    for name, codes in groups.items():
        picked = {c: n for c, n in sorted(by_code.items()) if codes is None or c in codes}
        count = sum(picked.values())
        rate = round(count / entries, 6) if entries else 0.0
        out[name] = {"count": count, "rate": rate, "threshold": THRESHOLDS[name],
                     "over_threshold": rate > THRESHOLDS[name], "by_code": picked}
    return out
