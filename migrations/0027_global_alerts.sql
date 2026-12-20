-- V37: global scammer alert subscribers.
CREATE TABLE IF NOT EXISTS security_alert_subscribers (
    user_discord_id VARCHAR(32) PRIMARY KEY,
    guild_id VARCHAR(32),
    subscribed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
SELECT 1;
