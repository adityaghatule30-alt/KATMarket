-- KAT Market Milestone B: shared multi-category marketplace.
-- Additive and idempotent. Cars keep vehicle_listings; Skins,
-- Houses/Apartments, Businesses and Other Items share
-- marketplace_listings. Asking price is separate from sold price;
-- a seller Mark Sold creates an UNVERIFIED sale record only.

BEGIN;

CREATE TABLE IF NOT EXISTS marketplace_listings (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    seller_discord_id VARCHAR(32) NOT NULL,
    category VARCHAR(32) NOT NULL,
    subcategory VARCHAR(64),
    title VARCHAR(160) NOT NULL,
    asking_price BIGINT NOT NULL CHECK (asking_price > 0),
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    sold_price BIGINT CHECK (sold_price IS NULL OR sold_price > 0),
    sale_verified BOOLEAN NOT NULL DEFAULT FALSE,
    expires_at TIMESTAMPTZ,
    review_channel_id VARCHAR(32),
    review_message_id VARCHAR(32),
    public_channel_id VARCHAR(32),
    public_message_id VARCHAR(32),
    reviewed_by_discord_id VARCHAR(32),
    reviewed_at TIMESTAMPTZ,
    rejection_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (category IN
        ('SKIN', 'PROPERTY', 'BUSINESS', 'OTHER')),
    CHECK (status IN
        ('PENDING', 'APPROVED', 'REJECTED', 'SOLD', 'EXPIRED',
         'REMOVED'))
);
-- Compatibility guards (auto): marketplace_listings
ALTER TABLE marketplace_listings
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS seller_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS category VARCHAR(32),
    ADD COLUMN IF NOT EXISTS subcategory VARCHAR(64),
    ADD COLUMN IF NOT EXISTS title VARCHAR(160),
    ADD COLUMN IF NOT EXISTS asking_price BIGINT,
    ADD COLUMN IF NOT EXISTS details JSONB,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS sold_price BIGINT,
    ADD COLUMN IF NOT EXISTS sale_verified BOOLEAN,
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS review_channel_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS review_message_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS public_channel_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS public_message_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reviewed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS rejection_reason TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

ALTER TABLE marketplace_listings
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS seller_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS category VARCHAR(32),
    ADD COLUMN IF NOT EXISTS subcategory VARCHAR(64),
    ADD COLUMN IF NOT EXISTS title VARCHAR(160),
    ADD COLUMN IF NOT EXISTS asking_price BIGINT,
    ADD COLUMN IF NOT EXISTS details JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    ADD COLUMN IF NOT EXISTS sold_price BIGINT,
    ADD COLUMN IF NOT EXISTS sale_verified BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS review_channel_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS review_message_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS public_channel_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS public_message_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reviewed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS rejection_reason TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

CREATE INDEX IF NOT EXISTS idx_marketplace_listings_search
    ON marketplace_listings (guild_id, category, status, asking_price);
CREATE INDEX IF NOT EXISTS idx_marketplace_listings_seller
    ON marketplace_listings (guild_id, seller_discord_id, status);
CREATE INDEX IF NOT EXISTS idx_marketplace_listings_title
    ON marketplace_listings (guild_id, LOWER(title));

CREATE TABLE IF NOT EXISTS marketplace_images (
    id BIGSERIAL PRIMARY KEY,
    listing_id BIGINT NOT NULL
        REFERENCES marketplace_listings (id),
    image_type VARCHAR(32) NOT NULL,
    bucket_name VARCHAR(128) NOT NULL,
    object_key TEXT NOT NULL,
    original_filename TEXT,
    content_type VARCHAR(64),
    file_size_bytes BIGINT,
    uploaded_by_discord_id VARCHAR(32),
    is_public BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): marketplace_images
ALTER TABLE marketplace_images
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS listing_id BIGINT,
    ADD COLUMN IF NOT EXISTS image_type VARCHAR(32),
    ADD COLUMN IF NOT EXISTS bucket_name VARCHAR(128),
    ADD COLUMN IF NOT EXISTS object_key TEXT,
    ADD COLUMN IF NOT EXISTS original_filename TEXT,
    ADD COLUMN IF NOT EXISTS content_type VARCHAR(64),
    ADD COLUMN IF NOT EXISTS file_size_bytes BIGINT,
    ADD COLUMN IF NOT EXISTS uploaded_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS is_public BOOLEAN,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_marketplace_images_listing
    ON marketplace_images (listing_id);

CREATE TABLE IF NOT EXISTS marketplace_reviews (
    id BIGSERIAL PRIMARY KEY,
    listing_id BIGINT NOT NULL
        REFERENCES marketplace_listings (id),
    guild_id VARCHAR(32) NOT NULL,
    staff_discord_id VARCHAR(32) NOT NULL,
    reviewer_discord_id VARCHAR(32) NOT NULL,
    decision VARCHAR(20) NOT NULL,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): marketplace_reviews
ALTER TABLE marketplace_reviews
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS listing_id BIGINT,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS staff_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reviewer_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS decision VARCHAR(20),
    ADD COLUMN IF NOT EXISTS reason TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

-- No unique final-review index: edited listings go through
-- re-review and legitimately accumulate multiple decision records.
-- Duplicate decisions are prevented by the atomic PENDING claim.
DROP INDEX IF EXISTS uq_marketplace_reviews_final;
CREATE INDEX IF NOT EXISTS idx_marketplace_reviews_listing
    ON marketplace_reviews (listing_id);

CREATE TABLE IF NOT EXISTS listing_price_history (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    category VARCHAR(32) NOT NULL,
    listing_id BIGINT NOT NULL,
    old_price BIGINT,
    new_price BIGINT NOT NULL CHECK (new_price > 0),
    changed_by_discord_id VARCHAR(32) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): listing_price_history
ALTER TABLE listing_price_history
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS category VARCHAR(32),
    ADD COLUMN IF NOT EXISTS listing_id BIGINT,
    ADD COLUMN IF NOT EXISTS old_price BIGINT,
    ADD COLUMN IF NOT EXISTS new_price BIGINT,
    ADD COLUMN IF NOT EXISTS changed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

ALTER TABLE listing_price_history
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS category VARCHAR(32),
    ADD COLUMN IF NOT EXISTS listing_id BIGINT,
    ADD COLUMN IF NOT EXISTS old_price BIGINT,
    ADD COLUMN IF NOT EXISTS new_price BIGINT,
    ADD COLUMN IF NOT EXISTS changed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

CREATE INDEX IF NOT EXISTS idx_price_history_listing
    ON listing_price_history (category, listing_id);

CREATE TABLE IF NOT EXISTS listing_sale_records (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    category VARCHAR(32) NOT NULL,
    listing_id BIGINT NOT NULL,
    seller_discord_id VARCHAR(32) NOT NULL,
    buyer_discord_id VARCHAR(32),
    sold_price BIGINT CHECK (sold_price IS NULL OR sold_price > 0),
    verified BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(24) NOT NULL DEFAULT 'SELLER_MARKED',
    marked_by_discord_id VARCHAR(32) NOT NULL,
    confirmed_by_discord_id VARCHAR(32),
    confirmed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (status IN ('SELLER_MARKED', 'VERIFIED', 'DISPUTED'))
);
-- Compatibility guards (auto): listing_sale_records
ALTER TABLE listing_sale_records
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS category VARCHAR(32),
    ADD COLUMN IF NOT EXISTS listing_id BIGINT,
    ADD COLUMN IF NOT EXISTS seller_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS buyer_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS sold_price BIGINT,
    ADD COLUMN IF NOT EXISTS verified BOOLEAN,
    ADD COLUMN IF NOT EXISTS status VARCHAR(24),
    ADD COLUMN IF NOT EXISTS marked_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS confirmed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS confirmed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

ALTER TABLE listing_sale_records
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS category VARCHAR(32),
    ADD COLUMN IF NOT EXISTS listing_id BIGINT,
    ADD COLUMN IF NOT EXISTS seller_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS buyer_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS sold_price BIGINT,
    ADD COLUMN IF NOT EXISTS verified BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS status VARCHAR(24) NOT NULL DEFAULT 'SELLER_MARKED',
    ADD COLUMN IF NOT EXISTS marked_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS confirmed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS confirmed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

CREATE INDEX IF NOT EXISTS idx_sale_records_listing
    ON listing_sale_records (category, listing_id);

-- Cars lifecycle columns (existing vehicle_listings preserved).
ALTER TABLE vehicle_listings
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS sold_price BIGINT,
    ADD COLUMN IF NOT EXISTS sale_verified BOOLEAN NOT NULL
        DEFAULT FALSE;

COMMIT;
