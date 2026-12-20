-- KAT Market V17: shop catalogue, inventory, profile customisation.
-- Root cause of "Shop item not found": shop_items was guild-scoped
-- and never seeded. Starter catalogue is global (guild_id NULL),
-- seeded idempotently by product_key. Additive, no drops of data.

ALTER TABLE shop_items ALTER COLUMN guild_id DROP NOT NULL;
ALTER TABLE shop_items ADD COLUMN IF NOT EXISTS product_key VARCHAR(64);
ALTER TABLE shop_items ADD COLUMN IF NOT EXISTS category VARCHAR(32)
    DEFAULT 'COSMETICS';
ALTER TABLE shop_items ADD COLUMN IF NOT EXISTS icon VARCHAR(16)
    DEFAULT '🎁';
ALTER TABLE shop_items ADD COLUMN IF NOT EXISTS status VARCHAR(20)
    DEFAULT 'ACTIVE';
ALTER TABLE shop_items ADD COLUMN IF NOT EXISTS stock INTEGER;
ALTER TABLE shop_items ADD COLUMN IF NOT EXISTS purchase_limit INTEGER;
ALTER TABLE shop_items ADD COLUMN IF NOT EXISTS is_permanent BOOLEAN
    DEFAULT FALSE;
ALTER TABLE shop_items ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ;
CREATE UNIQUE INDEX IF NOT EXISTS uq_shop_items_product_key
    ON shop_items (product_key) WHERE product_key IS NOT NULL;
UPDATE shop_items SET status = CASE WHEN is_active
    THEN 'ACTIVE' ELSE 'DISABLED' END WHERE status IS NULL;

ALTER TABLE user_inventory ADD COLUMN IF NOT EXISTS product_key
    VARCHAR(64);
ALTER TABLE user_inventory ADD COLUMN IF NOT EXISTS category
    VARCHAR(32);
ALTER TABLE user_inventory ADD COLUMN IF NOT EXISTS equipped BOOLEAN
    DEFAULT FALSE;
ALTER TABLE user_inventory ADD COLUMN IF NOT EXISTS expires_at
    TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS shop_purchases (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    shop_item_id BIGINT REFERENCES shop_items (id),
    product_key VARCHAR(64),
    item_name VARCHAR(120) NOT NULL,
    price_coins BIGINT NOT NULL,
    ledger_id BIGINT,
    idempotency_key VARCHAR(160) NOT NULL,
    delivery_status VARCHAR(20) NOT NULL DEFAULT 'DELIVERED',
    refunded_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (guild_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS profile_customisation (
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    theme VARCHAR(32) DEFAULT 'violet',
    banner_key VARCHAR(64),
    frame_key VARCHAR(64),
    title VARCHAR(80),
    about_me VARCHAR(300),
    accent_colour VARCHAR(16),
    is_public BOOLEAN NOT NULL DEFAULT TRUE,
    wallet_visible BOOLEAN NOT NULL DEFAULT FALSE,
    history_visible BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, discord_user_id)
);

-- Starter catalogue (provisional owner-editable prices).
INSERT INTO shop_items (guild_id, product_key, name, description,
    price_coins, item_type, category, icon, status, is_permanent,
    purchase_limit)
VALUES
(NULL,'violet_theme','Violet Profile Theme','Signature KAT violet profile theme.',500,'COSMETIC','COSMETICS','🟣','ACTIVE',TRUE,1),
(NULL,'neon_theme','Neon Profile Theme','Cyber neon profile theme.',750,'COSMETIC','COSMETICS','🌆','ACTIVE',TRUE,1),
(NULL,'royal_banner','Royal Profile Banner','Royal gold profile banner.',500,'COSMETIC','COSMETICS','👑','ACTIVE',TRUE,1),
(NULL,'dark_elite_banner','Dark Elite Banner','Dark elite profile banner.',650,'COSMETIC','COSMETICS','🌑','ACTIVE',TRUE,1),
(NULL,'silver_frame','Silver Avatar Frame','Silver avatar frame.',400,'COSMETIC','COSMETICS','🥈','ACTIVE',TRUE,1),
(NULL,'gold_frame','Gold Avatar Frame','Gold avatar frame.',1000,'COSMETIC','COSMETICS','🥇','ACTIVE',TRUE,1),
(NULL,'community_title','Community Member Title','Community Member profile title.',250,'TITLE','TITLES','🏷️','ACTIVE',TRUE,1),
(NULL,'collector_title','Collector Title','Collector profile title.',600,'TITLE','TITLES','💎','ACTIVE',TRUE,1),
(NULL,'wishlist_slots','Extra Wishlist Slots','+5 wishlist slots.',300,'UTILITY','MARKETPLACE','⭐','ACTIVE',TRUE,3),
(NULL,'highlight_token','Listing Highlight Token','Highlight one listing presentation.',200,'CONSUMABLE','MARKETPLACE','✨','ACTIVE',FALSE,NULL),
(NULL,'refresh_token','Listing Refresh Token','Refresh one listing presentation.',150,'CONSUMABLE','MARKETPLACE','🔄','ACTIVE',FALSE,NULL),
(NULL,'seasonal_badge','Seasonal Collector Badge','Limited seasonal collectible badge.',800,'COLLECTIBLE','COLLECTIBLES','🏅','ACTIVE',TRUE,1)
ON CONFLICT (product_key) WHERE product_key IS NOT NULL DO NOTHING;
