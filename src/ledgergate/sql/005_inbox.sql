-- Idempotent consumer: one row per event already applied. The handler's side effects
-- and this insert commit in one transaction, so a redelivered event is skipped.
CREATE TABLE inbox (
    event_id     uuid PRIMARY KEY,
    topic        text NOT NULL,
    processed_at timestamptz NOT NULL DEFAULT now()
);
