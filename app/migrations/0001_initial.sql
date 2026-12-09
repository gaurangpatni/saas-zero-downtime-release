-- 0001 baseline schema (release 1.4.0).
-- Subscription plans and the customer workspaces that use them.

CREATE TABLE plans (
    code                text PRIMARY KEY,
    name                text NOT NULL,
    seat_limit          integer NOT NULL CHECK (seat_limit > 0),
    monthly_price_cents integer NOT NULL CHECK (monthly_price_cents >= 0)
);

CREATE TABLE workspaces (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slug        text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9][a-z0-9-]{1,62}$'),
    name        text NOT NULL,
    plan_code   text NOT NULL REFERENCES plans (code),
    seats_used  integer NOT NULL DEFAULT 1 CHECK (seats_used >= 0),
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX workspaces_created_at_idx ON workspaces (created_at DESC);
