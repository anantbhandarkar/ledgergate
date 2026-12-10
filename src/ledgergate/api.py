"""FastAPI app. Routers in ledgergate.routes.* that expose `router` are included automatically."""

from __future__ import annotations

import importlib
import os
import pkgutil

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ledgergate import db, idempotency, ledger, payments
from ledgergate.auth import current_actor
from ledgergate.payments import Actor, PaymentError


class ProposeBody(BaseModel):
    payee: str
    amount_cents: int


def _jsonable(p: dict) -> dict:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in p.items()}


def create_app() -> FastAPI:
    app = FastAPI(title="LedgerGate", version="0.1.0")

    @app.exception_handler(PaymentError)
    def _payment_error(_: Request, exc: PaymentError):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/payments", status_code=201)
    def propose(body: ProposeBody, idempotency_key: str = Header(default=""),
                actor: Actor = Depends(current_actor)):
        if not idempotency_key or len(idempotency_key) > 255:
            raise HTTPException(400, "Idempotency-Key header is required")
        req_hash = idempotency.request_hash("POST", "/payments", body.model_dump())

        def work():
            p = payments.propose(conn, actor, payee=body.payee, amount_cents=body.amount_cents)
            return 201, _jsonable(p)

        with db.pool().connection() as conn:
            try:
                status, resp, replayed = idempotency.run(conn, actor.id, idempotency_key, req_hash, work)
            except idempotency.IdempotencyMismatch as e:
                raise HTTPException(422, f"Idempotency-Key reuse: {e}") from e
        return JSONResponse(resp, status_code=status,
                            headers={"Idempotent-Replayed": "true" if replayed else "false"})

    def _act(fn, *args, **kwargs):
        with db.pool().connection() as conn, conn.transaction():
            return _jsonable(fn(conn, *args, **kwargs))

    @app.get("/payments/{payment_id}")
    def get_payment(payment_id: int, actor: Actor = Depends(current_actor)):
        with db.pool().connection() as conn:
            p = payments.get(conn, payment_id)
        if actor.kind in ("user", "agent") and actor.user_ref != p["user_ref"]:
            raise HTTPException(404, "payment not found")
        return _jsonable(p)

    @app.post("/payments/{payment_id}/consent")
    def consent(payment_id: int, actor: Actor = Depends(current_actor)):
        return _act(payments.consent, actor, payment_id, granted_via="api")

    @app.post("/payments/{payment_id}/approve")
    def approve(payment_id: int, actor: Actor = Depends(current_actor)):
        return _act(payments.approve, actor, payment_id, cancel_window_s=payments.cancel_window_s())

    @app.post("/payments/{payment_id}/cancel")
    def cancel(payment_id: int, actor: Actor = Depends(current_actor)):
        return _act(payments.cancel, actor, payment_id)

    @app.post("/consents/{consent_id}/revoke")
    def revoke(consent_id: int, actor: Actor = Depends(current_actor)):
        with db.pool().connection() as conn, conn.transaction():
            return [_jsonable(p) for p in payments.revoke_consent(conn, actor, consent_id)]

    @app.get("/accounts/{code}/balance")
    def balance(code: str, actor: Actor = Depends(current_actor)):
        if actor.kind not in ("approver", "system") and code != payments.wallet(actor.user_ref or ""):
            raise HTTPException(404, "account not found")
        with db.pool().connection() as conn:
            try:
                return ledger.balance(conn, code)
            except KeyError as e:
                raise HTTPException(404, "account not found") from e

    from ledgergate import routes

    for mod in pkgutil.iter_modules(routes.__path__):
        m = importlib.import_module(f"ledgergate.routes.{mod.name}")
        if hasattr(m, "router"):
            app.include_router(m.router)
    return app


app = create_app() if os.environ.get("LEDGERGATE_EAGER_APP") else None
