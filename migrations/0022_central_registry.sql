-- V26: central headquarters registry. Neon = source of truth;
-- Discord messages are only announcements.
CREATE TABLE IF NOT EXISTS central_records (
    public_id VARCHAR(32) PRIMARY KEY,
    record_type VARCHAR(20) NOT NULL,
    origin_guild_id VARCHAR(32),
    owner_discord_id VARCHAR(32),
    related_table VARCHAR(60),
    related_id BIGINT,
    title VARCHAR(200),
    status VARCHAR(30) NOT NULL DEFAULT 'ACTIVE',
    visibility VARCHAR(20) NOT NULL DEFAULT 'PUBLIC',
    payload JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (related_table, related_id)
);
CREATE TABLE IF NOT EXISTS deal_registry (
    deal_id VARCHAR(32) PRIMARY KEY,
    listing_public_id VARCHAR(32),
    category VARCHAR(32),
    item_name VARCHAR(200),
    seller_discord_id VARCHAR(32),
    buyer_discord_id VARCHAR(32),
    origin_guild_id VARCHAR(32),
    middleman_discord_id VARCHAR(32),
    final_price BIGINT NOT NULL CHECK (final_price > 0),
    currency VARCHAR(16) NOT NULL DEFAULT 'GC',
    status VARCHAR(20) NOT NULL DEFAULT 'VERIFIED',
    sale_record_id BIGINT UNIQUE,
    completed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    announced_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS central_outbox (
    id BIGSERIAL PRIMARY KEY,
    event_type VARCHAR(60) NOT NULL,
    origin_guild_id VARCHAR(32),
    public_id VARCHAR(32),
    payload JSONB NOT NULL DEFAULT '{}',
    idempotency_key VARCHAR(200) NOT NULL UNIQUE,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    processed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_central_records_type
    ON central_records (record_type, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_deal_registry_origin
    ON deal_registry (origin_guild_id, completed_at DESC);
SELECT 1;
