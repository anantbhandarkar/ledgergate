"""Milestone 4, part 2: outbox relay over Kafka, idempotent consumer, retries, DLQ."""

from __future__ import annotations

import json
import random
import threading
import time
import uuid

import psycopg
import pytest
from confluent_kafka import Consumer
from confluent_kafka.admin import AdminClient, NewTopic

from ledgergate import events, outbox

BOOTSTRAP = outbox.bootstrap_servers()


# ---- helpers ---------------------------------------------------------------------------


@pytest.fixture
def topic():
    name = f"t.{uuid.uuid4().hex[:10]}"
    admin = AdminClient({"bootstrap.servers": BOOTSTRAP})
    for fut in admin.create_topics([NewTopic(name, 1, 1), NewTopic(f"{name}.dlq", 1, 1)]).values():
        fut.result(timeout=15)
    yield name
    admin.delete_topics([name, f"{name}.dlq"])


def read_topic(name: str, want: int, timeout: float = 15.0) -> list:
    """Read from the start with a throwaway group until `want` messages or timeout."""
    c = Consumer({"bootstrap.servers": BOOTSTRAP, "group.id": f"reader-{uuid.uuid4().hex}",
                  "auto.offset.reset": "earliest", "enable.auto.commit": False})
    c.subscribe([name])
    out, end = [], time.time() + timeout
    try:
        while time.time() < end and len(out) < want:
            m = c.poll(0.5)
            if m is not None and not m.error():
                out.append(m)
        # linger briefly so unexpected extras show up
        extra_end = time.time() + 1.5
        while time.time() < extra_end:
            m = c.poll(0.3)
            if m is not None and not m.error():
                out.append(m)
    finally:
        c.close()
    return out


def seed(conn, topic: str, payloads: list[dict]) -> list[str]:
    ids = [events.enqueue(conn, topic, f"k{i}", p) for i, p in enumerate(payloads)]
    conn.commit()
    return ids


def make_side_table(conn) -> None:
    conn.execute("CREATE TABLE side_effects (id bigserial PRIMARY KEY, event_id text NOT NULL)")  # no UNIQUE on purpose
    conn.commit()


def apply_handler(conn, event: dict) -> None:
    if event.get("poison"):
        raise ValueError("poison message")
    conn.execute("INSERT INTO side_effects (event_id) VALUES (%s)", (event["event_id"],))


def side_effect_ids(url: str) -> list[str]:
    with psycopg.connect(url) as c:
        return [r[0] for r in c.execute("SELECT event_id FROM side_effects ORDER BY id")]


# ---- backoff (pure) --------------------------------------------------------------------


def test_backoff_within_bounds_and_grows():
    rng = random.Random(1234)
    cap, base = 10.0, 0.5
    means = []
    for attempt in range(0, 6):
        vals = [outbox.backoff_delay(attempt, base=base, cap=cap, rng=rng) for _ in range(2000)]
        assert all(0.0 <= v <= cap for v in vals)
        # full jitter: ceiling for attempt n is min(cap, base * 2**n)
        assert max(vals) <= min(cap, base * 2**attempt) + 1e-9
        means.append(sum(vals) / len(vals))
    # expected means: 0.25, 0.5, 1, 2, 4, 5(cap 10 -> 8/2=4? ceiling min(10,16)=10 -> 5)
    assert means == sorted(means) and means[-1] > 4 * means[0]
    # huge attempt numbers stay capped and do not overflow
    assert 0.0 <= outbox.backoff_delay(10_000, base=base, cap=cap, rng=rng) <= cap


def test_backoff_is_deterministic_for_a_seed():
    a = [outbox.backoff_delay(n, rng=random.Random(99)) for n in range(5)]
    b = [outbox.backoff_delay(n, rng=random.Random(99)) for n in range(5)]
    assert a == b


# ---- relay + consumer ------------------------------------------------------------------


@pytest.mark.kafka
def test_relay_publishes_key_payload_and_event_id_header(fresh_db, conn, topic):
    ids = seed(conn, topic, [{"n": 1}, {"n": 2}])
    producer = outbox.make_producer(BOOTSTRAP)
    assert outbox.relay_once(fresh_db, producer) == 2
    msgs = read_topic(topic, 2)
    assert [m.key().decode() for m in msgs] == ["k0", "k1"]
    assert [json.loads(m.value())["n"] for m in msgs] == [1, 2]
    assert [dict(m.headers())["event_id"].decode() for m in msgs] == ids
    rows = conn.execute("SELECT published_at, attempts FROM outbox ORDER BY id").fetchall()
    assert all(r["published_at"] is not None and r["attempts"] == 1 for r in rows)
    assert outbox.relay_once(fresh_db, producer) == 0


@pytest.mark.kafka
def test_crash_after_send_duplicates_but_consumer_applies_once(fresh_db, conn, topic):
    make_side_table(conn)
    ids = seed(conn, topic, [{"n": i} for i in range(3)])
    producer = outbox.make_producer(BOOTSTRAP)

    with pytest.raises(outbox.RelayCrash):
        outbox.relay_once(fresh_db, producer, crash_after_send=True)
    # broker has the messages, the database does not know
    assert conn.execute("SELECT count(*) AS n FROM outbox WHERE published_at IS NULL").fetchone()["n"] == 3

    assert outbox.relay_once(fresh_db, producer) == 3  # restarted relay sends them again
    msgs = read_topic(topic, 6)
    assert len(msgs) == 6
    assert sorted(dict(m.headers())["event_id"].decode() for m in msgs) == sorted(ids * 2)

    stats = outbox.consume(fresh_db, topic, f"g-{uuid.uuid4().hex}", apply_handler,
                           bootstrap=BOOTSTRAP, until=lambda s: s.applied + s.skipped >= 6, timeout=30)
    assert (stats.applied, stats.skipped, stats.dead_lettered) == (3, 3, 0)
    assert sorted(side_effect_ids(fresh_db)) == sorted(ids)  # exactly once each


@pytest.mark.kafka
def test_poison_message_goes_to_dlq_and_later_messages_apply(fresh_db, conn, topic):
    make_side_table(conn)
    ids = seed(conn, topic, [{"n": 1}, {"poison": True}, {"n": 3}])
    outbox.relay_once(fresh_db, outbox.make_producer(BOOTSTRAP))

    calls: list[str] = []

    def counting(conn_, event):
        calls.append(event["event_id"])
        apply_handler(conn_, event)

    group = f"g-{uuid.uuid4().hex}"
    stats = outbox.consume(fresh_db, topic, group, counting, bootstrap=BOOTSTRAP, max_attempts=3,
                           base=0.01, cap=0.05, rng=random.Random(5),
                           until=lambda s: s.applied + s.dead_lettered >= 3, timeout=30)
    assert (stats.applied, stats.dead_lettered) == (2, 1)
    assert calls.count(ids[1]) == 3  # N attempts on the poison message, no more
    assert sorted(side_effect_ids(fresh_db)) == sorted([ids[0], ids[2]])

    dlq = read_topic(f"{topic}.dlq", 1)
    assert len(dlq) == 1
    h = {k: v.decode() for k, v in dlq[0].headers()}
    assert h["event_id"] == ids[1] and h["error"] == "ValueError: poison message"
    assert h["attempts"] == "3" and h["original_topic"] == topic
    assert json.loads(dlq[0].value())["poison"] is True

    # offset was committed: the same group sees nothing again
    again = outbox.consume(fresh_db, topic, group, counting, bootstrap=BOOTSTRAP, until=lambda s: False, timeout=4)
    assert (again.applied, again.skipped, again.dead_lettered) == (0, 0, 0)


@pytest.mark.kafka
def test_failed_handler_leaves_no_inbox_row(fresh_db, conn, topic):
    make_side_table(conn)
    seed(conn, topic, [{"poison": True}])
    outbox.relay_once(fresh_db, outbox.make_producer(BOOTSTRAP))
    outbox.consume(fresh_db, topic, f"g-{uuid.uuid4().hex}", apply_handler, bootstrap=BOOTSTRAP, max_attempts=2,
                   base=0.01, cap=0.02, until=lambda s: s.dead_lettered >= 1, timeout=30)
    assert conn.execute("SELECT count(*) AS n FROM inbox").fetchone()["n"] == 0


@pytest.mark.kafka
def test_two_relays_never_publish_a_row_twice(fresh_db, conn, topic):
    ids = seed(conn, topic, [{"n": i} for i in range(60)])
    errors: list[BaseException] = []

    def run():
        try:
            p = outbox.make_producer(BOOTSTRAP)
            while outbox.relay_once(fresh_db, p, batch_size=5):
                pass
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=run) for _ in range(2)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    assert not errors
    msgs = read_topic(topic, 60)
    got = [dict(m.headers())["event_id"].decode() for m in msgs]
    assert sorted(got) == sorted(ids)  # all present, none twice
    assert conn.execute("SELECT count(*) AS n FROM outbox WHERE published_at IS NULL OR attempts <> 1").fetchone()["n"] == 0
