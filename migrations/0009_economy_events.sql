-- Milestone F: KAT Coins economy + Events.
-- Immutable ledger, no negative balances, idempotent operations.
-- Coin purchase pricing / cash withdrawal stay gated (feature flags).

BEGIN;

CREATE TABLE IF NOT EXISTS coin_wallets (
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    balance BIGINT NOT NULL DEFAULT 0 CHECK (balance >= 0),
    is_frozen BOOLEAN NOT NULL DEFAULT FALSE,
    xp BIGINT NOT NULL DEFAULT 0,
    reputation INTEGER NOT NULL DEFAULT 0,
    daily_streak INTEGER NOT NULL DEFAULT 0,
    last_daily_at TIMESTAMPTZ,
    profile_title VARCHAR(80),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, discord_user_id)
);
-- Compatibility guards (auto): coin_wallets
ALTER TABLE coin_wallets
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS balance BIGINT,
    ADD COLUMN IF NOT EXISTS is_frozen BOOLEAN,
    ADD COLUMN IF NOT EXISTS xp BIGINT,
    ADD COLUMN IF NOT EXISTS reputation INTEGER,
    ADD COLUMN IF NOT EXISTS daily_streak INTEGER,
    ADD COLUMN IF NOT EXISTS last_daily_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS profile_title VARCHAR(80),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS coin_ledger (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    amount BIGINT NOT NULL CHECK (amount <> 0),
    balance_after BIGINT NOT NULL CHECK (balance_after >= 0),
    entry_type VARCHAR(30) NOT NULL,
    counterparty_discord_id VARCHAR(32),
    idempotency_key VARCHAR(120) NOT NULL,
    note TEXT,
    created_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (guild_id, idempotency_key)
);
-- Compatibility guards (auto): coin_ledger
ALTER TABLE coin_ledger
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS amount BIGINT,
    ADD COLUMN IF NOT EXISTS balance_after BIGINT,
    ADD COLUMN IF NOT EXISTS entry_type VARCHAR(30),
    ADD COLUMN IF NOT EXISTS counterparty_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(120),
    ADD COLUMN IF NOT EXISTS note TEXT,
    ADD COLUMN IF NOT EXISTS created_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS redeem_codes (
    code VARCHAR(40) PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    amount BIGINT NOT NULL CHECK (amount > 0),
    max_uses INTEGER NOT NULL DEFAULT 1 CHECK (max_uses >= 1),
    uses INTEGER NOT NULL DEFAULT 0,
    expires_at TIMESTAMPTZ,
    created_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): redeem_codes
ALTER TABLE redeem_codes
    ADD COLUMN IF NOT EXISTS code VARCHAR(40),
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS amount BIGINT,
    ADD COLUMN IF NOT EXISTS max_uses INTEGER,
    ADD COLUMN IF NOT EXISTS uses INTEGER,
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS created_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS redeem_code_uses (
    code VARCHAR(40) NOT NULL REFERENCES redeem_codes (code),
    discord_user_id VARCHAR(32) NOT NULL,
    redeemed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (code, discord_user_id)
);
-- Compatibility guards (auto): redeem_code_uses
ALTER TABLE redeem_code_uses
    ADD COLUMN IF NOT EXISTS code VARCHAR(40),
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS redeemed_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS shop_items (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    name VARCHAR(120) NOT NULL,
    description TEXT,
    price_coins BIGINT NOT NULL CHECK (price_coins > 0),
    item_type VARCHAR(30) NOT NULL DEFAULT 'ITEM',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): shop_items
ALTER TABLE shop_items
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS description TEXT,
    ADD COLUMN IF NOT EXISTS price_coins BIGINT,
    ADD COLUMN IF NOT EXISTS item_type VARCHAR(30),
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS user_inventory (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    shop_item_id BIGINT REFERENCES shop_items (id),
    item_name VARCHAR(120) NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
    acquired_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): user_inventory
ALTER TABLE user_inventory
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS shop_item_id BIGINT,
    ADD COLUMN IF NOT EXISTS item_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS quantity INTEGER,
    ADD COLUMN IF NOT EXISTS acquired_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS badges (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    name VARCHAR(80) NOT NULL,
    description TEXT,
    UNIQUE (guild_id, name)
);
-- Compatibility guards (auto): badges
ALTER TABLE badges
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS name VARCHAR(80),
    ADD COLUMN IF NOT EXISTS description TEXT;

CREATE TABLE IF NOT EXISTS user_badges (
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    badge_id BIGINT NOT NULL REFERENCES badges (id),
    awarded_by_discord_id VARCHAR(32),
    awarded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, discord_user_id, badge_id)
);
-- Compatibility guards (auto): user_badges
ALTER TABLE user_badges
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS badge_id BIGINT,
    ADD COLUMN IF NOT EXISTS awarded_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS awarded_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS events (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    host_discord_id VARCHAR(32) NOT NULL,
    event_type VARCHAR(30) NOT NULL,
    title VARCHAR(160) NOT NULL,
    description TEXT,
    location VARCHAR(200),
    starts_at TIMESTAMPTZ NOT NULL,
    rewards TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    approved_by_discord_id VARCHAR(32),
    winner_discord_id VARCHAR(32),
    result_note TEXT,
    reminder_24h_sent BOOLEAN NOT NULL DEFAULT FALSE,
    reminder_1h_sent BOOLEAN NOT NULL DEFAULT FALSE,
    reminder_10m_sent BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (event_type IN ('GIVEAWAY', 'CAR_MEET', 'AUCTION',
                          'COMPETITION', 'HOUSE_TOUR', 'OTHER')),
    CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED',
                      'CANCELLED', 'COMPLETED'))
);
-- Compatibility guards (auto): events
ALTER TABLE events
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS host_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS event_type VARCHAR(30),
    ADD COLUMN IF NOT EXISTS title VARCHAR(160),
    ADD COLUMN IF NOT EXISTS description TEXT,
    ADD COLUMN IF NOT EXISTS location VARCHAR(200),
    ADD COLUMN IF NOT EXISTS starts_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS rewards TEXT,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS approved_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS winner_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS result_note TEXT,
    ADD COLUMN IF NOT EXISTS reminder_24h_sent BOOLEAN,
    ADD COLUMN IF NOT EXISTS reminder_1h_sent BOOLEAN,
    ADD COLUMN IF NOT EXISTS reminder_10m_sent BOOLEAN,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS event_registrations (
    event_id BIGINT NOT NULL REFERENCES events (id),
    discord_user_id VARCHAR(32) NOT NULL,
    registered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    attended BOOLEAN,
    PRIMARY KEY (event_id, discord_user_id)
);
-- Compatibility guards (auto): event_registrations
ALTER TABLE event_registrations
    ADD COLUMN IF NOT EXISTS event_id BIGINT,
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS registered_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS attended BOOLEAN;

CREATE TABLE IF NOT EXISTS auction_bids (
    id BIGSERIAL PRIMARY KEY,
    event_id BIGINT NOT NULL REFERENCES events (id),
    bidder_discord_id VARCHAR(32) NOT NULL,
    amount BIGINT NOT NULL CHECK (amount > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): auction_bids
ALTER TABLE auction_bids
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS event_id BIGINT,
    ADD COLUMN IF NOT EXISTS bidder_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS amount BIGINT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_auction_bids_event
    ON auction_bids (event_id, amount DESC);

COMMIT;
