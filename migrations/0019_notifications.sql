-- V19: smart DM notification system + giveaways.
CREATE TABLE IF NOT EXISTS notification_events (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32),
    recipient_discord_id VARCHAR(32) NOT NULL,
    category VARCHAR(32) NOT NULL,
    title VARCHAR(200) NOT NULL,
    body TEXT NOT NULL,
    related_id VARCHAR(80),
    idempotency_key VARCHAR(200) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS notification_deliveries (
    id BIGSERIAL PRIMARY KEY,
    event_id BIGINT NOT NULL REFERENCES notification_events (id),
    channel VARCHAR(20) NOT NULL DEFAULT 'DISCORD_DM',
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    next_retry_at TIMESTAMPTZ,
    locked_at TIMESTAMPTZ,
    last_error TEXT,
    delivered_at TIMESTAMPTZ,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (event_id, channel)
);
CREATE TABLE IF NOT EXISTS notification_preferences (
    guild_id VARCHAR(32) NOT NULL DEFAULT 'GLOBAL',
    discord_user_id VARCHAR(32) NOT NULL,
    category VARCHAR(32) NOT NULL,
    discord_dm BOOLEAN NOT NULL DEFAULT TRUE,
    whatsapp BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, discord_user_id, category)
);
CREATE TABLE IF NOT EXISTS giveaways (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    title VARCHAR(160) NOT NULL,
    prize VARCHAR(200) NOT NULL,
    prize_coins BIGINT NOT NULL DEFAULT 0,
    status VARCHAR(20) NOT NULL DEFAULT 'OPEN',
    winner_discord_id VARCHAR(32),
    claim_deadline TIMESTAMPTZ,
    claimed_at TIMESTAMPTZ,
    created_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS giveaway_entries (
    giveaway_id BIGINT NOT NULL REFERENCES giveaways (id),
    discord_user_id VARCHAR(32) NOT NULL,
    entered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (giveaway_id, discord_user_id)
);
CREATE INDEX IF NOT EXISTS idx_notif_deliveries_due
    ON notification_deliveries (status, next_retry_at);
CREATE INDEX IF NOT EXISTS idx_notif_events_recipient
    ON notification_events (recipient_discord_id, created_at DESC);
