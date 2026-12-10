"""Rails read-only views: the ACH return-rate dashboard and the reconciliation exceptions queue.

Only approver and system actors can read them.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from ledgergate import db, reconcile
from ledgergate.auth import current_actor
from ledgergate.payments import Actor
from ledgergate.rails import metrics

router = APIRouter()


def _ops_only(actor: Actor = Depends(current_actor)) -> Actor:
    if actor.kind not in ("approver", "system"):
        raise HTTPException(403, "only approvers and systems can read rails data")
    return actor


def _jsonable(row: dict) -> dict:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in row.items()}


@router.get("/metrics/returns")
def returns_dashboard(days: int = Query(default=60, ge=1, le=365), _: Actor = Depends(_ops_only)):
    with db.pool().connection() as conn:
        return metrics.return_rates(conn, days=days)


@router.get("/recon/exceptions")
def recon_exceptions(limit: int = Query(default=500, ge=1, le=5000), _: Actor = Depends(_ops_only)):
    with db.pool().connection() as conn:
        return {"exceptions": [_jsonable(r) for r in reconcile.open_exceptions(conn, limit=limit)]}
