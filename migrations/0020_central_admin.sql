-- V20: central Admin Server + channel management.
CREATE TABLE IF NOT EXISTS config_audit_logs (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32),
    actor_discord_id VARCHAR(32) NOT NULL,
    action VARCHAR(64) NOT NULL,
    details JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE vehicle_listings ADD COLUMN IF NOT EXISTS
    central_review_channel_id VARCHAR(32);
ALTER TABLE vehicle_listings ADD COLUMN IF NOT EXISTS
    central_review_message_id VARCHAR(32);
CREATE INDEX IF NOT EXISTS idx_config_audit_guild
    ON config_audit_logs (guild_id, created_at DESC);
SELECT 1;
