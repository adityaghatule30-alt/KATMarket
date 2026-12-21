-- V48: Partner Server Setup System.
CREATE TABLE IF NOT EXISTS partner_activation_codes (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    application_id BIGINT,
    code_hash VARCHAR(64) NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ,
    used_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS partner_configurations (
    guild_id VARCHAR(32) PRIMARY KEY,
    status VARCHAR(24) NOT NULL DEFAULT 'PENDING_ACTIVATION',
    channels JSONB NOT NULL DEFAULT '{}'::jsonb,
    roles JSONB NOT NULL DEFAULT '{}'::jsonb,
    features JSONB NOT NULL DEFAULT
        '{"notifications":true,"verification":false,"announcements":true}'::jsonb,
    activated_at TIMESTAMPTZ,
    activated_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS partner_activity_logs (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    actor_discord_id VARCHAR(32),
    action VARCHAR(64) NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
SELECT 1;
