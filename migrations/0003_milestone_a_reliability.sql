-- KAT Market Milestone A reliability (additive, idempotent).
--
-- * Durable retry queue for Discord side effects (public edit/delete,
--   staff copy update, seller DM) with dedupe keys, atomic claiming
--   and backoff. A failed DM/edit can be retried without recording a
--   second approval decision.
-- * vehicle_listings.created_at guaranteed for submission cooldowns.
-- * staff_role_configs.created_by_discord_id preserved/backfilled.
--
-- Nothing is dropped or deleted. Existing records, constraints,
-- permissions, overrides, audit history and appointment metadata are
-- preserved.

BEGIN;

CREATE TABLE IF NOT EXISTS discord_action_queue (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    listing_id BIGINT NOT NULL,
    action_type VARCHAR(32) NOT NULL,
    dedupe_key VARCHAR(160) NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    locked_at TIMESTAMPTZ,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (dedupe_key),
    CHECK (status IN ('PENDING', 'PROCESSING', 'DONE', 'FAILED'))
);
-- Compatibility guards (auto): discord_action_queue
ALTER TABLE discord_action_queue
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS listing_id BIGINT,
    ADD COLUMN IF NOT EXISTS action_type VARCHAR(32),
    ADD COLUMN IF NOT EXISTS dedupe_key VARCHAR(160),
    ADD COLUMN IF NOT EXISTS payload JSONB,
    ADD COLUMN IF NOT EXISTS status VARCHAR(16),
    ADD COLUMN IF NOT EXISTS attempts INTEGER,
    ADD COLUMN IF NOT EXISTS next_attempt_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS locked_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS last_error TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

ALTER TABLE discord_action_queue
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS listing_id BIGINT,
    ADD COLUMN IF NOT EXISTS action_type VARCHAR(32),
    ADD COLUMN IF NOT EXISTS dedupe_key VARCHAR(160),
    ADD COLUMN IF NOT EXISTS payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
    ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS locked_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS last_error TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

CREATE UNIQUE INDEX IF NOT EXISTS uq_discord_action_queue_dedupe
    ON discord_action_queue (dedupe_key);

CREATE INDEX IF NOT EXISTS idx_discord_action_queue_due
    ON discord_action_queue (status, next_attempt_at);

CREATE INDEX IF NOT EXISTS idx_discord_action_queue_listing
    ON discord_action_queue (guild_id, listing_id);

ALTER TABLE vehicle_listings
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

ALTER TABLE staff_role_configs
    ADD COLUMN IF NOT EXISTS created_by_discord_id VARCHAR(32);

UPDATE staff_role_configs
SET created_by_discord_id = configured_by_discord_id
WHERE created_by_discord_id IS NULL;

COMMIT;
