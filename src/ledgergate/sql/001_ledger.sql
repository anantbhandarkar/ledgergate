-- Double-entry ledger. Append-only. Every transfer must balance: sum(debits) = sum(credits).
-- Two-phase transfers follow the TigerBeetle model: a 'pending' transfer holds funds,
-- then exactly one 'post' or 'void' transfer resolves it (unique pending_id).

CREATE TABLE accounts (
    id          bigserial PRIMARY KEY,
    code        text UNIQUE NOT NULL,
    kind        text NOT NULL CHECK (kind IN ('asset', 'liability', 'equity', 'income', 'expense')),
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE transfers (
    id           bigserial PRIMARY KEY,
    kind         text NOT NULL CHECK (kind IN ('single', 'pending', 'post', 'void', 'reversal')),
    pending_id   bigint UNIQUE REFERENCES transfers(id),
    reverses_id  bigint UNIQUE REFERENCES transfers(id),
    external_ref text,
    memo         text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    CHECK ((kind IN ('post', 'void')) = (pending_id IS NOT NULL)),
    CHECK ((kind = 'reversal') = (reverses_id IS NOT NULL))
);

CREATE TABLE entries (
    id           bigserial PRIMARY KEY,
    transfer_id  bigint NOT NULL REFERENCES transfers(id),
    account_id   bigint NOT NULL REFERENCES accounts(id),
    side         text NOT NULL CHECK (side IN ('debit', 'credit')),
    amount_cents bigint NOT NULL CHECK (amount_cents > 0)
);
CREATE INDEX entries_transfer_idx ON entries (transfer_id);
CREATE INDEX entries_account_idx ON entries (account_id);

-- Balance check runs at COMMIT (deferred), after all entries of the transfer exist.
CREATE FUNCTION ledger_check_balanced() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    t_kind text;
    d bigint;
    c bigint;
    n int;
BEGIN
    SELECT kind INTO t_kind FROM transfers WHERE id = NEW.transfer_id;
    SELECT coalesce(sum(amount_cents) FILTER (WHERE side = 'debit'), 0),
           coalesce(sum(amount_cents) FILTER (WHERE side = 'credit'), 0),
           count(*)
      INTO d, c, n
      FROM entries WHERE transfer_id = NEW.transfer_id;
    IF t_kind = 'void' AND n > 0 THEN
        RAISE EXCEPTION 'void transfer % must have no entries', NEW.transfer_id;
    END IF;
    IF t_kind <> 'void' AND (n < 2 OR d <> c) THEN
        RAISE EXCEPTION 'unbalanced transfer %: debits % credits % entries %', NEW.transfer_id, d, c, n;
    END IF;
    RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER entries_balanced
    AFTER INSERT ON entries DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION ledger_check_balanced();

-- A non-void transfer with no entries at all is also unbalanced.
CREATE FUNCTION ledger_check_has_entries() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.kind <> 'void' AND NOT EXISTS (SELECT 1 FROM entries WHERE transfer_id = NEW.id) THEN
        RAISE EXCEPTION 'transfer % has no entries', NEW.id;
    END IF;
    RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER transfers_have_entries
    AFTER INSERT ON transfers DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION ledger_check_has_entries();

-- Append-only: no UPDATE, DELETE or TRUNCATE on ledger tables.
CREATE FUNCTION reject_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only: % rejected', TG_TABLE_NAME, TG_OP;
END $$;

CREATE TRIGGER accounts_append_only BEFORE UPDATE OR DELETE ON accounts
    FOR EACH ROW EXECUTE FUNCTION reject_mutation();
CREATE TRIGGER transfers_append_only BEFORE UPDATE OR DELETE ON transfers
    FOR EACH ROW EXECUTE FUNCTION reject_mutation();
CREATE TRIGGER entries_append_only BEFORE UPDATE OR DELETE ON entries
    FOR EACH ROW EXECUTE FUNCTION reject_mutation();
CREATE TRIGGER accounts_no_truncate BEFORE TRUNCATE ON accounts
    FOR EACH STATEMENT EXECUTE FUNCTION reject_mutation();
CREATE TRIGGER transfers_no_truncate BEFORE TRUNCATE ON transfers
    FOR EACH STATEMENT EXECUTE FUNCTION reject_mutation();
CREATE TRIGGER entries_no_truncate BEFORE TRUNCATE ON entries
    FOR EACH STATEMENT EXECUTE FUNCTION reject_mutation();
