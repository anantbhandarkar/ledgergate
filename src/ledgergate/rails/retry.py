"""ACH return retry policy. Pure: no database, no clock.

Nacha rules: an entry returned R01 (insufficient funds) or R09 (uncollected funds) may be
re-presented at most 2 more times. Unauthorized, closed or invalid account returns
(R02, R03, R04, R05, R07, R10, R29, ...) must never be re-presented. Unknown codes are not retried.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

RETRYABLE = frozenset({"R01", "R09"})
MAX_REPRESENTMENTS = 2
BASE_DELAY = timedelta(days=2)


@dataclass(frozen=True)
class RetryDecision:
    retry: bool
    delay: timedelta | None
    reason: str


def decide(return_code: str, representments_done: int, *, base_delay: timedelta = BASE_DELAY) -> RetryDecision:
    """Decide whether to re-present after a return. Backoff doubles: 2 days, then 4 days."""
    if return_code not in RETRYABLE:
        return RetryDecision(False, None, f"{return_code or 'empty code'} is never re-presented")
    if representments_done >= MAX_REPRESENTMENTS:
        return RetryDecision(False, None, f"{return_code}: {MAX_REPRESENTMENTS} re-presentments already used")
    return RetryDecision(True, base_delay * (2 ** representments_done),
                         f"{return_code}: re-presentment {representments_done + 1} of {MAX_REPRESENTMENTS}")
