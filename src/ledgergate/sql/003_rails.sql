-- Rails: bank files, bank records, provider events, ACH retry attempts, reconciliation runs and exceptions.
-- Test data only. Bank files are what the (simulated) bank sent or received; they are never edited.

CREATE SEQUENCE ach_trace_seq;

CREATE TABLE bank_files (
    id          bigserial PRIMARY KEY,
    direction   text NOT NULL CHECK (direction IN ('outbound', 'inbound')),
    kind        text NOT NULL CHECK (kind IN ('origination', 'settlement', 'return')),
    body        text NOT NULL,
    sha256      text,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- One row per line that matters: an outgoing entry (a presentment), a settlement line or a return.
CREATE TABLE bank_records (
    id               bigserial PRIMARY KEY,
    file_id          bigint NOT NULL REFERENCES bank_files(id),
    kind             text NOT NULL CHECK (kind IN ('entry', 'settlement', 'return')),
    payment_id       bigint REFERENCES payments(id),
    rail_ref         text NOT NULL,
    trace_number     text NOT NULL,
    original_trace   text,                     -- returns: the trace of the returned entry
    presentment      int,                      -- entries: 1 = first, 2..3 = re-presentments
    transaction_code text,
    amount_cents     bigint NOT NULL CHECK (amount_cents > 0),
    return_code      text,
    recorded_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX bank_records_rail_ref_idx ON bank_records (rail_ref);
CREATE INDEX bank_records_trace_idx ON bank_records (trace_number);
CREATE INDEX bank_records_kind_time_idx ON bank_records (kind, recorded_at);
CREATE UNIQUE INDEX bank_records_one_entry_per_trace ON bank_records (trace_number) WHERE kind = 'entry';

CREATE TRIGGER bank_files_append_only BEFORE UPDATE OR DELETE ON bank_files
    FOR EACH ROW EXECUTE FUNCTION reject_mutation();
CREATE TRIGGER bank_records_append_only BEFORE UPDATE OR DELETE ON bank_records
    FOR EACH ROW EXECUTE FUNCTION reject_mutation();

-- Plaid-shaped transfer events, stored as received (event/sync).
CREATE TABLE provider_events (
    id              bigserial PRIMARY KEY,
    provider        text NOT NULL,
    event_id        bigint NOT NULL,
    rail_ref        text NOT NULL,             -- the provider transfer id
    event_type      text NOT NULL,
    amount_cents    bigint NOT NULL,
    ach_return_code text,
    occurred_at     timestamptz,
    raw             jsonb NOT NULL,
    received_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (provider, event_id)
);
CREATE INDEX provider_events_rail_ref_idx ON provider_events (rail_ref);
CREATE TRIGGER provider_events_append_only BEFORE UPDATE OR DELETE ON provider_events
    FOR EACH ROW EXECUTE FUNCTION reject_mutation();

-- A scheduled re-presentment after a retryable return (R01, R09). At most 2 per payment.
CREATE TABLE retry_attempts (
    id              bigserial PRIMARY KEY,
    payment_id      bigint NOT NULL REFERENCES payments(id),
    representment   int NOT NULL CHECK (representment BETWEEN 1 AND 2),
    return_code     text NOT NULL,
    next_attempt_at timestamptz NOT NULL,
    status          text NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled', 'presented')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (payment_id, representment)
);

CREATE TABLE recon_runs (
    id          bigserial PRIMARY KEY,
    started_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    found       int,
    new         int
);

-- The exceptions queue. One open row per (rail_ref, type): a re-run never adds a duplicate.
CREATE TABLE recon_exceptions (
    id           bigserial PRIMARY KEY,
    rail_ref     text NOT NULL,
    type         text NOT NULL CHECK (type IN ('missing_in_ledger', 'missing_in_bank', 'missing_in_provider',
                                              'amount_mismatch', 'status_mismatch', 'duplicate')),
    details      jsonb NOT NULL DEFAULT '{}'::jsonb,
    status       text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
    first_run_id bigint NOT NULL REFERENCES recon_runs(id),
    last_run_id  bigint NOT NULL REFERENCES recon_runs(id),
    created_at   timestamptz NOT NULL DEFAULT now(),
    resolved_at  timestamptz
);
CREATE UNIQUE INDEX recon_exceptions_one_open ON recon_exceptions (rail_ref, type) WHERE status = 'open';
