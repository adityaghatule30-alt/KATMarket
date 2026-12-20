-- V35: announcement publisher.
CREATE TABLE IF NOT EXISTS announcements (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    creator_discord_id VARCHAR(32) NOT NULL,
    channel_id VARCHAR(32),
    message_id VARCHAR(32),
    title VARCHAR(200),
    content TEXT NOT NULL,
    style VARCHAR(32) NOT NULL DEFAULT 'STANDARD',
    status VARCHAR(20) NOT NULL DEFAULT 'DRAFT',
    scheduled_at TIMESTAMPTZ,
    published_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
SELECT 1;
