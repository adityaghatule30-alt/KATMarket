-- Milestone I: WhatsApp (official Business Platform only) + ops.
-- Inactive until credentials/configuration are supplied.
-- Discord remains the primary system of record.

BEGIN;

CREATE TABLE IF NOT EXISTS whatsapp_optins (
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    phone_number VARCHAR(32) NOT NULL,
    opted_in BOOLEAN NOT NULL DEFAULT TRUE,
    opted_in_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    opted_out_at TIMESTAMPTZ,
    PRIMARY KEY (guild_id, discord_user_id)
);
-- Compatibility guards (auto): whatsapp_optins
ALTER TABLE whatsapp_optins
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS phone_number VARCHAR(32),
    ADD COLUMN IF NOT EXISTS opted_in BOOLEAN,
    ADD COLUMN IF NOT EXISTS opted_in_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS opted_out_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS whatsapp_messages (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32),
    phone_number VARCHAR(32) NOT NULL,
    template_name VARCHAR(80) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'QUEUED',
    provider_message_id VARCHAR(120),
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sent_at TIMESTAMPTZ,
    CHECK (status IN ('QUEUED', 'SENT', 'FAILED', 'SKIPPED'))
);
-- Compatibility guards (auto): whatsapp_messages
ALTER TABLE whatsapp_messages
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS phone_number VARCHAR(32),
    ADD COLUMN IF NOT EXISTS template_name VARCHAR(80),
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS provider_message_id VARCHAR(120),
    ADD COLUMN IF NOT EXISTS error TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS sent_at TIMESTAMPTZ;

COMMIT;
