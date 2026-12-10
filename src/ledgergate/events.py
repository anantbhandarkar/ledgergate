"""Transactional outbox: enqueue an event in the caller's transaction.

The relay (ledgergate.outbox) publishes rows to Kafka later. Because the event row
commits with the state change, we never lose an event and never publish a ghost one.
"""

from __future__ import annotations

import json
import uuid

TOPIC_PAYMENTS = "payments.events"


def enqueue(conn, topic: str, key: str, payload: dict) -> str:
    event_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO outbox (event_id, topic, key, payload) VALUES (%s, %s, %s, %s)",
        (event_id, topic, key, json.dumps({**payload, "event_id": event_id}, default=str)),
    )
    return event_id
