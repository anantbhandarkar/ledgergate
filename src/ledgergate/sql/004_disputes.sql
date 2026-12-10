-- Card disputes (Stripe test mode): processed webhook events, captured charges, dispute cases.

-- Each Stripe event id applies once. The row commits with the ledger entries it caused.
CREATE TABLE stripe_events (
    event_id    text PRIMARY KEY,
    type        text NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now()
);

-- A captured card top-up, so a dispute can find the user and the ledger transfer.
CREATE TABLE stripe_charges (
    charge_id    text PRIMARY KEY,
    user_ref     text NOT NULL,
    amount_cents bigint NOT NULL CHECK (amount_cents > 0),
    transfer_id  bigint NOT NULL REFERENCES transfers(id),
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE disputes (
    dispute_id         text PRIMARY KEY,
    charge_id          text NOT NULL REFERENCES stripe_charges(charge_id),
    amount_cents       bigint NOT NULL CHECK (amount_cents > 0),
    fee_cents          bigint NOT NULL CHECK (fee_cents >= 0),
    status             text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'won', 'lost', 'closed_other')),
    opened_transfer_id bigint NOT NULL REFERENCES transfers(id),
    closed_transfer_id bigint REFERENCES transfers(id),
    opened_at          timestamptz NOT NULL DEFAULT now(),
    closed_at          timestamptz
);
CREATE INDEX disputes_charge_idx ON disputes (charge_id);
