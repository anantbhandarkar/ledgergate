"""POST /webhooks/stripe: signed Stripe events for card top-ups and disputes."""

from __future__ import annotations

import os

import stripe
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from ledgergate import db, disputes

router = APIRouter()


@router.post("/webhooks/stripe")
async def stripe_webhook(request: Request):
    secret = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
    if not secret:
        raise HTTPException(503, "webhook secret not configured")
    payload = await request.body()
    try:
        event = stripe.Webhook.construct_event(payload, request.headers.get("stripe-signature", ""), secret)
    except (ValueError, stripe.SignatureVerificationError) as e:
        raise HTTPException(400, "invalid signature or payload") from e
    event = event.to_dict() if hasattr(event, "to_dict") else dict(event)
    try:
        with db.pool().connection() as conn, conn.transaction():
            result = disputes.handle_event(conn, event)
    except disputes.DisputeError as e:
        return JSONResponse({"detail": str(e)}, status_code=409)
    return {"result": result}
