-- Payments, consent, idempotency, audit log and the transactional outbox.

CREATE TABLE consents (
    id               bigserial PRIMARY KEY,
    user_ref         text NOT NULL,
    payee            text NOT NULL,
    max_amount_cents bigint NOT NULL CHECK (max_amount_cents > 0),
    granted_via      text NOT NULL,          -- for example 'mcp_elicitation' or 'api'
    granted_at       timestamptz NOT NULL DEFAULT now(),
    revoked_at       timestamptz
);

CREATE TABLE payments (
    id               bigserial PRIMARY KEY,
    user_ref         text NOT NULL,
    payee            text NOT NULL,
    amount_cents     bigint NOT NULL CHECK (amount_cents > 0),
    state            text NOT NULL DEFAULT 'proposed' CHECK (state IN (
                        'proposed', 'consented', 'approved', 'pending', 'submitted',
                        'settled', 'returned', 'reversed', 'canceled', 'expired')),
    proposed_by      text NOT NULL,
    approved_by      text,
    consent_id       bigint REFERENCES consents(id),
    cancel_after     timestamptz,            -- end of the cancel window
    hold_transfer_id bigint REFERENCES transfers(id),
    rail             text,
    rail_ref         text UNIQUE,
    return_code      text,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX payments_state_idx ON payments (state);

CREATE TABLE payment_events (
    id          bigserial PRIMARY KEY,
    payment_id  bigint NOT NULL REFERENCES payments(id),
    from_state  text,
    to_state    text NOT NULL,
    actor       text NOT NULL,
    at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE idempotency_keys (
    scope        text NOT NULL,              -- the caller (actor) that owns the key
    key          text NOT NULL,
    request_hash text NOT NULL,
    status_code  int,
    response     jsonb,
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (scope, key)
);

-- Hash-chained audit log: hash = sha256(prev_hash || canonical_json(row)).
CREATE TABLE audit_log (
    seq        bigserial PRIMARY KEY,
    at         timestamptz NOT NULL DEFAULT now(),
    actor      text NOT NULL,
    action     text NOT NULL,
    subject    text NOT NULL,
    data       jsonb NOT NULL DEFAULT '{}'::jsonb,
    prev_hash  text NOT NULL,
    hash       text NOT NULL UNIQUE
);
CREATE TRIGGER audit_append_only BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION reject_mutation();
CREATE TRIGGER audit_no_truncate BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION reject_mutation();

-- Transactional outbox: written in the same transaction as the state change.
CREATE TABLE outbox (
    id           bigserial PRIMARY KEY,
    event_id     uuid NOT NULL UNIQUE,
    topic        text NOT NULL,
    key          text NOT NULL,
    payload      jsonb NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz,
    attempts     int NOT NULL DEFAULT 0
);
CREATE INDEX outbox_unpublished_idx ON outbox (id) WHERE published_at IS NULL;
