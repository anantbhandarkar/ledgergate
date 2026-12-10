"""Outbox relay and idempotent consumer over Kafka (Redpanda).

Delivery is at-least-once: the relay sends, flushes, and only then marks rows published.
A crash between the two leaves a duplicate on the topic. The consumer removes the
duplicate effect with the `inbox` table: handler effects and the inbox insert share one
database transaction, and the Kafka offset is committed only after that transaction.
Messages that fail `max_attempts` times go to `<topic>.dlq` with error headers.
"""

from __future__ import annotations

import json
import os
import random
import time
from dataclasses import dataclass
from typing import Callable

import psycopg
from confluent_kafka import Consumer, Producer

CLAIM_SQL = """
SELECT id, event_id, topic, key, payload::text
FROM outbox WHERE published_at IS NULL
ORDER BY id LIMIT %s
FOR UPDATE SKIP LOCKED
"""


class RelayCrash(Exception):
    """Raised by the test fault hook: broker accepted the messages, database did not commit."""


def bootstrap_servers() -> str:
    return os.environ.get("KAFKA_BOOTSTRAP", "localhost:19092")


def make_producer(bootstrap: str | None = None) -> Producer:
    return Producer({"bootstrap.servers": bootstrap or bootstrap_servers(), "enable.idempotence": True,
                     "acks": "all"})


def backoff_delay(attempt: int, base: float = 0.5, cap: float = 30.0, rng=random) -> float:
    """Exponential backoff with full jitter: uniform(0, min(cap, base * 2**attempt))."""
    ceiling = cap if attempt >= 64 else min(cap, base * (2 ** attempt))
    return rng.uniform(0.0, ceiling)


def relay_once(url: str, producer: Producer, *, batch_size: int = 100, crash_after_send: bool = False) -> int:
    """Claim a batch, publish it, flush, mark published. Returns the number of rows published.

    Rows stay locked (SKIP LOCKED hides them from other relays) until commit. With
    crash_after_send=True the relay raises RelayCrash after the flush and before the
    commit, so the rows stay unpublished while the broker already holds the messages.
    """
    errors: list = []

    def on_delivery(err, _msg):
        if err is not None:
            errors.append(err)

    with psycopg.connect(url) as c:
        with c.transaction():
            rows = c.execute(CLAIM_SQL, (batch_size,)).fetchall()
            if not rows:
                return 0
            for _id, event_id, topic, key, payload in rows:
                producer.produce(topic, key=key, value=payload, headers={"event_id": str(event_id)},
                                 on_delivery=on_delivery)
            remaining = producer.flush(30)
            if errors or remaining:
                raise RuntimeError(f"publish failed: {errors[:1] or remaining} undelivered")
            if crash_after_send:
                raise RelayCrash("crashed after broker accepted, before published_at committed")
            c.execute("UPDATE outbox SET published_at = now(), attempts = attempts + 1 WHERE id = ANY(%s)",
                      ([r[0] for r in rows],))
    return len(rows)


@dataclass
class ConsumeStats:
    applied: int = 0
    skipped: int = 0
    dead_lettered: int = 0


def _apply_once(url: str, topic: str, event_id: str, event: dict, handler: Callable) -> bool:
    """One transaction: inbox insert + handler. True if applied, False if duplicate."""
    with psycopg.connect(url) as c:
        with c.transaction():
            row = c.execute("INSERT INTO inbox (event_id, topic) VALUES (%s, %s) "
                            "ON CONFLICT (event_id) DO NOTHING RETURNING event_id", (event_id, topic)).fetchone()
            if row is None:
                return False
            handler(c, event)
            return True


def consume(url: str, topic: str, group: str, handler: Callable, *, bootstrap: str | None = None,
            max_attempts: int = 5, base: float = 0.5, cap: float = 30.0, rng=random,
            sleep: Callable[[float], None] = time.sleep, until: Callable[[ConsumeStats], bool] | None = None,
            timeout: float = 60.0) -> ConsumeStats:
    """Consume `topic` until `until(stats)` is true or `timeout` seconds pass."""
    stats = ConsumeStats()
    bs = bootstrap or bootstrap_servers()
    consumer = Consumer({"bootstrap.servers": bs, "group.id": group, "auto.offset.reset": "earliest",
                         "enable.auto.commit": False})
    dlq_producer = make_producer(bs)
    consumer.subscribe([topic])
    end = time.time() + timeout
    try:
        while time.time() < end and not (until and until(stats)):
            msg = consumer.poll(0.5)
            if msg is None or msg.error():
                continue
            headers = {k: v.decode() for k, v in (msg.headers() or [])}
            attempt, last_error = 0, None
            while attempt < max_attempts:
                attempt += 1
                try:
                    event = json.loads(msg.value())
                    event_id = headers.get("event_id") or event["event_id"]
                    if _apply_once(url, msg.topic(), event_id, event, handler):
                        stats.applied += 1
                    else:
                        stats.skipped += 1
                    last_error = None
                    break
                except Exception as e:  # noqa: BLE001 - any handler failure is retried, then dead-lettered
                    last_error = e
                    if attempt < max_attempts:
                        sleep(backoff_delay(attempt - 1, base=base, cap=cap, rng=rng))
            if last_error is not None:
                dlq_headers = {**headers, "error": f"{type(last_error).__name__}: {last_error}",
                               "attempts": str(attempt), "original_topic": msg.topic(),
                               "original_partition": str(msg.partition()), "original_offset": str(msg.offset())}
                dlq_producer.produce(f"{msg.topic()}.dlq", key=msg.key(), value=msg.value(), headers=dlq_headers)
                if dlq_producer.flush(30):
                    raise RuntimeError("dead-letter publish failed; offset not committed")
                stats.dead_lettered += 1
            consumer.commit(message=msg, asynchronous=False)  # only after the DB commit / DLQ publish
    finally:
        consumer.close()
    return stats
