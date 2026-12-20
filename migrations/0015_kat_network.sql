-- KAT Market V15: KAT Network cross-server marketplace syndication.
-- Additive, idempotent, no drops.

CREATE TABLE IF NOT EXISTS network_servers (
    guild_id VARCHAR(32) PRIMARY KEY,
    status VARCHAR(24) NOT NULL DEFAULT 'NOT_JOINED',
    terms_accepted_by_discord_id VARCHAR(32),
    terms_accepted_at TIMESTAMPTZ,
    approved_by_discord_id VARCHAR(32),
    joined_at TIMESTAMPTZ,
    left_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS network_server_settings (
    guild_id VARCHAR(32) PRIMARY KEY,
    publish_mode VARCHAR(16) NOT NULL DEFAULT 'OFF',
    receive_mode VARCHAR(16) NOT NULL DEFAULT 'OFF',
    publish_categories JSONB NOT NULL DEFAULT '[]'::jsonb,
    receive_categories JSONB NOT NULL DEFAULT '[]'::jsonb,
    trusted_only BOOLEAN NOT NULL DEFAULT FALSE,
    notifications_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_by_discord_id VARCHAR(32),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS network_connections (
    source_guild_id VARCHAR(32) NOT NULL,
    destination_guild_id VARCHAR(32) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (source_guild_id, destination_guild_id)
);

CREATE TABLE IF NOT EXISTS network_listing_consent (
    source_table VARCHAR(16) NOT NULL,
    listing_id BIGINT NOT NULL,
    guild_id VARCHAR(32) NOT NULL,
    seller_discord_id VARCHAR(32) NOT NULL,
    consent BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (source_table, listing_id)
);

CREATE TABLE IF NOT EXISTS network_listing_snapshots (
    id BIGSERIAL PRIMARY KEY,
    public_id VARCHAR(32) NOT NULL UNIQUE,
    source_table VARCHAR(16) NOT NULL,
    listing_id BIGINT NOT NULL,
    origin_guild_id VARCHAR(32) NOT NULL,
    origin_guild_name VARCHAR(160),
    category VARCHAR(32) NOT NULL,
    title VARCHAR(200) NOT NULL,
    asking_price BIGINT NOT NULL,
    public_details JSONB NOT NULL DEFAULT '{}'::jsonb,
    seller_discord_id VARCHAR(32) NOT NULL,
    seller_display_name VARCHAR(120),
    status VARCHAR(20) NOT NULL DEFAULT 'APPROVED',
    consent BOOLEAN NOT NULL DEFAULT FALSE,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source_table, listing_id)
);
CREATE INDEX IF NOT EXISTS idx_network_snapshots_search
    ON network_listing_snapshots (status, category, asking_price);
CREATE INDEX IF NOT EXISTS idx_network_snapshots_origin
    ON network_listing_snapshots (origin_guild_id);

CREATE TABLE IF NOT EXISTS network_listing_publications (
    id BIGSERIAL PRIMARY KEY,
    snapshot_id BIGINT NOT NULL
        REFERENCES network_listing_snapshots (id),
    destination_guild_id VARCHAR(32) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    channel_id VARCHAR(32),
    message_id VARCHAR(32),
    snapshot_version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (snapshot_id, destination_guild_id)
);
CREATE INDEX IF NOT EXISTS idx_network_publications_dest
    ON network_listing_publications (destination_guild_id, status);

CREATE TABLE IF NOT EXISTS network_syndication_jobs (
    id BIGSERIAL PRIMARY KEY,
    action VARCHAR(40) NOT NULL,
    source_guild_id VARCHAR(32) NOT NULL,
    destination_guild_id VARCHAR(32) NOT NULL,
    snapshot_id BIGINT REFERENCES network_listing_snapshots (id),
    publication_id BIGINT
        REFERENCES network_listing_publications (id),
    snapshot_version INTEGER NOT NULL DEFAULT 1,
    idempotency_key VARCHAR(200) NOT NULL UNIQUE,
    status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    next_retry_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    locked_at TIMESTAMPTZ,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_network_jobs_due
    ON network_syndication_jobs (status, next_retry_at);

CREATE TABLE IF NOT EXISTS network_inquiries (
    id BIGSERIAL PRIMARY KEY,
    snapshot_id BIGINT NOT NULL
        REFERENCES network_listing_snapshots (id),
    buyer_discord_id VARCHAR(32) NOT NULL,
    buyer_guild_id VARCHAR(32) NOT NULL,
    seller_discord_id VARCHAR(32) NOT NULL,
    origin_guild_id VARCHAR(32) NOT NULL,
    message TEXT,
    status VARCHAR(16) NOT NULL DEFAULT 'OPEN',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS network_reports (
    id BIGSERIAL PRIMARY KEY,
    snapshot_id BIGINT NOT NULL
        REFERENCES network_listing_snapshots (id),
    reporter_discord_id VARCHAR(32) NOT NULL,
    reporter_guild_id VARCHAR(32) NOT NULL,
    reason TEXT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'OPEN',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS network_blocklists (
    guild_id VARCHAR(32) NOT NULL,
    blocked_guild_id VARCHAR(32) NOT NULL,
    category VARCHAR(32),
    created_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_network_blocklist
    ON network_blocklists
    (guild_id, blocked_guild_id, COALESCE(category, ''));

CREATE TABLE IF NOT EXISTS network_audit_logs (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32),
    actor_discord_id VARCHAR(32),
    action_key VARCHAR(64) NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
