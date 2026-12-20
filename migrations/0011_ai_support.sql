-- Milestone H: KAT AI companion + Errors & Fixes support.
-- Passive channel analysis OFF by default. AI has read-only tools
-- only and can never approve listings, move coins/money, modify
-- deals, or access private staff/reporter/investigation data.

BEGIN;

CREATE TABLE IF NOT EXISTS ai_settings (
    guild_id VARCHAR(32) PRIMARY KEY,
    mode VARCHAR(20) NOT NULL DEFAULT 'mention',
    enabled_channel_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    personality_note TEXT,
    daily_budget INTEGER NOT NULL DEFAULT 200,
    monthly_budget INTEGER NOT NULL DEFAULT 3000,
    updated_by_discord_id VARCHAR(32),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (mode IN ('mention', 'smart', 'off'))
);
-- Compatibility guards (auto): ai_settings
ALTER TABLE ai_settings
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS mode VARCHAR(20),
    ADD COLUMN IF NOT EXISTS enabled_channel_ids JSONB,
    ADD COLUMN IF NOT EXISTS personality_note TEXT,
    ADD COLUMN IF NOT EXISTS daily_budget INTEGER,
    ADD COLUMN IF NOT EXISTS monthly_budget INTEGER,
    ADD COLUMN IF NOT EXISTS updated_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS ai_usage (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    user_discord_id VARCHAR(32) NOT NULL,
    channel_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): ai_usage
ALTER TABLE ai_usage
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS user_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS channel_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_ai_usage_guild_time
    ON ai_usage (guild_id, created_at);

CREATE TABLE IF NOT EXISTS ai_context (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    user_discord_id VARCHAR(32) NOT NULL,
    role VARCHAR(20) NOT NULL,
    content TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL
        DEFAULT (NOW() + INTERVAL '1 hour'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): ai_context
ALTER TABLE ai_context
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS user_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS role VARCHAR(20),
    ADD COLUMN IF NOT EXISTS content TEXT,
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS support_reports (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    reporter_discord_id VARCHAR(32) NOT NULL,
    title VARCHAR(160) NOT NULL,
    description TEXT NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'SUBMITTED',
    assigned_staff_id VARCHAR(32),
    resolution TEXT,
    member_confirmed BOOLEAN,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    closed_at TIMESTAMPTZ,
    CHECK (status IN ('SUBMITTED', 'UNDER_REVIEW',
                      'FIX_IN_PROGRESS', 'AWAITING_MEMBER',
                      'RESOLVED', 'CLOSED'))
);
-- Compatibility guards (auto): support_reports
ALTER TABLE support_reports
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reporter_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS title VARCHAR(160),
    ADD COLUMN IF NOT EXISTS description TEXT,
    ADD COLUMN IF NOT EXISTS status VARCHAR(24),
    ADD COLUMN IF NOT EXISTS assigned_staff_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS resolution TEXT,
    ADD COLUMN IF NOT EXISTS member_confirmed BOOLEAN,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS closed_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS support_messages (
    id BIGSERIAL PRIMARY KEY,
    report_id BIGINT NOT NULL REFERENCES support_reports (id),
    author_discord_id VARCHAR(32) NOT NULL,
    is_staff BOOLEAN NOT NULL DEFAULT FALSE,
    content TEXT NOT NULL,
    attachment_key TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): support_messages
ALTER TABLE support_messages
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS report_id BIGINT,
    ADD COLUMN IF NOT EXISTS author_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS is_staff BOOLEAN,
    ADD COLUMN IF NOT EXISTS content TEXT,
    ADD COLUMN IF NOT EXISTS attachment_key TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

COMMIT;
