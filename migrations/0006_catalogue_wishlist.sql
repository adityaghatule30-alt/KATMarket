-- Milestone C: vehicle catalogue, aliases and wishlist.
-- Additive/idempotent. Catalogue is independent of seller listings;
-- listings keep their own asking price, screenshots and history.

BEGIN;

CREATE TABLE IF NOT EXISTS vehicle_catalogue (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    name VARCHAR(160) NOT NULL,
    normalized_name VARCHAR(160) NOT NULL,
    state_price BIGINT CHECK (state_price IS NULL OR state_price > 0),
    reference_image_key TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    created_by_discord_id VARCHAR(32),
    updated_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (guild_id, normalized_name),
    CHECK (status IN ('ACTIVE', 'MERGED', 'REMOVED'))
);
-- Compatibility guards (auto): vehicle_catalogue
ALTER TABLE vehicle_catalogue
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS normalized_name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS state_price BIGINT,
    ADD COLUMN IF NOT EXISTS reference_image_key TEXT,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS created_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS updated_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS vehicle_catalogue_aliases (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    catalogue_id BIGINT NOT NULL REFERENCES vehicle_catalogue (id),
    alias VARCHAR(160) NOT NULL,
    normalized_alias VARCHAR(160) NOT NULL,
    created_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (guild_id, normalized_alias)
);
-- Compatibility guards (auto): vehicle_catalogue_aliases
ALTER TABLE vehicle_catalogue_aliases
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS catalogue_id BIGINT,
    ADD COLUMN IF NOT EXISTS alias VARCHAR(160),
    ADD COLUMN IF NOT EXISTS normalized_alias VARCHAR(160),
    ADD COLUMN IF NOT EXISTS created_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_catalogue_aliases_catalogue
    ON vehicle_catalogue_aliases (catalogue_id);

ALTER TABLE vehicle_listings
    ADD COLUMN IF NOT EXISTS catalogue_id BIGINT
        REFERENCES vehicle_catalogue (id);

CREATE TABLE IF NOT EXISTS wishlist_entries (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    user_discord_id VARCHAR(32) NOT NULL,
    catalogue_id BIGINT REFERENCES vehicle_catalogue (id),
    query_text VARCHAR(160) NOT NULL,
    normalized_query VARCHAR(160) NOT NULL,
    max_price BIGINT CHECK (max_price IS NULL OR max_price > 0),
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    expires_at TIMESTAMPTZ NOT NULL
        DEFAULT (NOW() + INTERVAL '15 days'),
    expiry_notified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (status IN ('ACTIVE', 'EXPIRED', 'REMOVED'))
);
-- Compatibility guards (auto): wishlist_entries
ALTER TABLE wishlist_entries
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS user_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS catalogue_id BIGINT,
    ADD COLUMN IF NOT EXISTS query_text VARCHAR(160),
    ADD COLUMN IF NOT EXISTS normalized_query VARCHAR(160),
    ADD COLUMN IF NOT EXISTS max_price BIGINT,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS expiry_notified_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_wishlist_match
    ON wishlist_entries (guild_id, status, normalized_query);
CREATE INDEX IF NOT EXISTS idx_wishlist_user
    ON wishlist_entries (guild_id, user_discord_id, status);

CREATE TABLE IF NOT EXISTS wishlist_notifications (
    id BIGSERIAL PRIMARY KEY,
    wishlist_entry_id BIGINT NOT NULL
        REFERENCES wishlist_entries (id),
    listing_id BIGINT NOT NULL,
    notified_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (wishlist_entry_id, listing_id)
);
-- Compatibility guards (auto): wishlist_notifications
ALTER TABLE wishlist_notifications
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS wishlist_entry_id BIGINT,
    ADD COLUMN IF NOT EXISTS listing_id BIGINT,
    ADD COLUMN IF NOT EXISTS notified_at TIMESTAMPTZ;

COMMIT;
