-- Milestone G: Partner network + staff center support.
-- Partner feeds carry PUBLIC data only: never private reports,
-- reporter identities, staff info or internal records.

BEGIN;

CREATE TABLE IF NOT EXISTS partner_servers (
    guild_id VARCHAR(32) PRIMARY KEY,
    announcement_channel_id VARCHAR(32),
    feed_categories JSONB NOT NULL DEFAULT '[]'::jsonb,
    feeds_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    is_main_server BOOLEAN NOT NULL DEFAULT FALSE,
    setup_by_discord_id VARCHAR(32),
    verified_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): partner_servers
ALTER TABLE partner_servers
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS announcement_channel_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS feed_categories JSONB,
    ADD COLUMN IF NOT EXISTS feeds_enabled BOOLEAN,
    ADD COLUMN IF NOT EXISTS is_verified BOOLEAN,
    ADD COLUMN IF NOT EXISTS is_main_server BOOLEAN,
    ADD COLUMN IF NOT EXISTS setup_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS verified_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS partner_feed_deliveries (
    id BIGSERIAL PRIMARY KEY,
    partner_guild_id VARCHAR(32) NOT NULL,
    feed_category VARCHAR(40) NOT NULL,
    source_type VARCHAR(40) NOT NULL,
    source_id BIGINT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    delivered_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (partner_guild_id, feed_category, source_type, source_id),
    CHECK (status IN ('PENDING', 'DELIVERED', 'FAILED'))
);
-- Compatibility guards (auto): partner_feed_deliveries
ALTER TABLE partner_feed_deliveries
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS partner_guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS feed_category VARCHAR(40),
    ADD COLUMN IF NOT EXISTS source_type VARCHAR(40),
    ADD COLUMN IF NOT EXISTS source_id BIGINT,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS delivered_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

COMMIT;
