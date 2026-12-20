-- V13: Community Hub + integrity fixes. Additive/idempotent.

BEGIN;

-- Disputed deals keep the middleman occupied.
DROP INDEX IF EXISTS uq_deals_one_active_middleman;
CREATE UNIQUE INDEX IF NOT EXISTS uq_deals_one_active_middleman
    ON deals (guild_id, middleman_discord_id)
    WHERE status IN ('ASSIGNED', 'DISPUTED')
      AND middleman_discord_id IS NOT NULL;

ALTER TABLE deals
    ADD COLUMN IF NOT EXISTS ticket_status VARCHAR(20)
        NOT NULL DEFAULT 'NONE';

-- Exactly one verified sale record per listing.
CREATE UNIQUE INDEX IF NOT EXISTS uq_verified_sale_per_listing
    ON listing_sale_records (guild_id, category, listing_id)
    WHERE verified = TRUE;

-- Event reminder outbox (claim/retry, at-least-once).
CREATE TABLE IF NOT EXISTS event_reminder_outbox (
    id BIGSERIAL PRIMARY KEY,
    event_id BIGINT NOT NULL REFERENCES events (id),
    discord_user_id VARCHAR(32) NOT NULL,
    reminder_label VARCHAR(20) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    delivered_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (event_id, discord_user_id, reminder_label),
    CHECK (status IN ('PENDING', 'SENT', 'FAILED'))
);
-- Compatibility guards (auto): event_reminder_outbox
ALTER TABLE event_reminder_outbox
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS event_id BIGINT,
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reminder_label VARCHAR(20),
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS attempts INTEGER,
    ADD COLUMN IF NOT EXISTS next_attempt_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS delivered_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

ALTER TABLE events
    ADD COLUMN IF NOT EXISTS max_participants INTEGER,
    ADD COLUMN IF NOT EXISTS announcement_channel_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS announcement_message_id VARCHAR(32);

-- Partner delivery retry/backoff/lease.
ALTER TABLE partner_feed_deliveries
    ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS next_attempt_at TIMESTAMPTZ
        NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS locked_at TIMESTAMPTZ;

ALTER TABLE partner_servers
    ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN NOT NULL
        DEFAULT FALSE;

-- Community Hub: donations (separate from coins/ads/fees/fund).
CREATE TABLE IF NOT EXISTS donations (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    donor_discord_id VARCHAR(32) NOT NULL,
    amount BIGINT NOT NULL CHECK (amount > 0),
    currency VARCHAR(10) NOT NULL DEFAULT 'INR',
    payment_method VARCHAR(40),
    payment_reference VARCHAR(120),
    proof_object_key TEXT,
    is_anonymous BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(24) NOT NULL DEFAULT 'PENDING_VERIFICATION',
    reviewed_by_discord_id VARCHAR(32),
    review_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (status IN ('PENDING_VERIFICATION', 'CONFIRMED',
                      'REJECTED', 'REFUNDED', 'CANCELLED'))
);
-- Compatibility guards (auto): donations
ALTER TABLE donations
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS donor_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS amount BIGINT,
    ADD COLUMN IF NOT EXISTS currency VARCHAR(10),
    ADD COLUMN IF NOT EXISTS payment_method VARCHAR(40),
    ADD COLUMN IF NOT EXISTS payment_reference VARCHAR(120),
    ADD COLUMN IF NOT EXISTS proof_object_key TEXT,
    ADD COLUMN IF NOT EXISTS is_anonymous BOOLEAN,
    ADD COLUMN IF NOT EXISTS status VARCHAR(24),
    ADD COLUMN IF NOT EXISTS reviewed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS review_note TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;
CREATE UNIQUE INDEX IF NOT EXISTS uq_donation_payment_reference
    ON donations (guild_id, payment_reference)
    WHERE payment_reference IS NOT NULL;

CREATE TABLE IF NOT EXISTS community_config (
    guild_id VARCHAR(32) PRIMARY KEY,
    donation_upi_id VARCHAR(120),
    donation_qr_object_key TEXT,
    donation_note TEXT,
    supporter_role_id VARCHAR(32),
    advertisement_channel_id VARCHAR(32),
    event_channel_id VARCHAR(32),
    ticket_category_id VARCHAR(32),
    updated_by_discord_id VARCHAR(32),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): community_config
ALTER TABLE community_config
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS donation_upi_id VARCHAR(120),
    ADD COLUMN IF NOT EXISTS donation_qr_object_key TEXT,
    ADD COLUMN IF NOT EXISTS donation_note TEXT,
    ADD COLUMN IF NOT EXISTS supporter_role_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS advertisement_channel_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS event_channel_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS ticket_category_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS updated_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS help_articles (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    slug VARCHAR(80) NOT NULL,
    title VARCHAR(160) NOT NULL,
    body TEXT NOT NULL,
    category VARCHAR(60) NOT NULL DEFAULT 'General',
    updated_by_discord_id VARCHAR(32),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (guild_id, slug)
);
-- Compatibility guards (auto): help_articles
ALTER TABLE help_articles
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS slug VARCHAR(80),
    ADD COLUMN IF NOT EXISTS title VARCHAR(160),
    ADD COLUMN IF NOT EXISTS body TEXT,
    ADD COLUMN IF NOT EXISTS category VARCHAR(60),
    ADD COLUMN IF NOT EXISTS updated_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

-- Tickets extend support_reports (no second model).
ALTER TABLE support_reports
    ADD COLUMN IF NOT EXISTS category VARCHAR(40)
        NOT NULL DEFAULT 'Technical Bug',
    ADD COLUMN IF NOT EXISTS ticket_channel_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS claimed_by_discord_id VARCHAR(32);

CREATE TABLE IF NOT EXISTS advertisements (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    advertiser_discord_id VARCHAR(32) NOT NULL,
    category VARCHAR(40) NOT NULL,
    title VARCHAR(160) NOT NULL,
    description TEXT NOT NULL,
    image_object_key TEXT,
    destination_url TEXT,
    placement VARCHAR(60),
    starts_at TIMESTAMPTZ,
    ends_at TIMESTAMPTZ,
    contact_details VARCHAR(160),
    is_sponsored BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING_REVIEW',
    reviewed_by_discord_id VARCHAR(32),
    published_message_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (status IN ('DRAFT', 'PENDING_REVIEW', 'APPROVED',
                      'REJECTED', 'SCHEDULED', 'ACTIVE',
                      'EXPIRED', 'CANCELLED'))
);
-- Compatibility guards (auto): advertisements
ALTER TABLE advertisements
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS advertiser_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS category VARCHAR(40),
    ADD COLUMN IF NOT EXISTS title VARCHAR(160),
    ADD COLUMN IF NOT EXISTS description TEXT,
    ADD COLUMN IF NOT EXISTS image_object_key TEXT,
    ADD COLUMN IF NOT EXISTS destination_url TEXT,
    ADD COLUMN IF NOT EXISTS placement VARCHAR(60),
    ADD COLUMN IF NOT EXISTS starts_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS ends_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS contact_details VARCHAR(160),
    ADD COLUMN IF NOT EXISTS is_sponsored BOOLEAN,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS reviewed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS published_message_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS whatsapp_webhook_events (
    id BIGSERIAL PRIMARY KEY,
    event_type VARCHAR(60),
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    processed BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): whatsapp_webhook_events
ALTER TABLE whatsapp_webhook_events
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS event_type VARCHAR(60),
    ADD COLUMN IF NOT EXISTS payload JSONB,
    ADD COLUMN IF NOT EXISTS processed BOOLEAN,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE UNIQUE INDEX IF NOT EXISTS uq_help_articles_guild_slug
    ON help_articles (guild_id, slug);
CREATE UNIQUE INDEX IF NOT EXISTS uq_community_config_guild
    ON community_config (guild_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_event_reminder_outbox
    ON event_reminder_outbox (event_id, discord_user_id,
                              reminder_label);

COMMIT;
