-- Milestone E: Middleman + transactions.
-- Financial models (real-money trading, fees, deposits deduction,
-- Guarantee Fund, 20%, 10/90) stay GATED OFF in feature flags until
-- explicit owner approval + legal/payment/game-rule review.
-- Collateral is a liability, never revenue. The bot does not hold
-- or transfer real money.

BEGIN;

CREATE TABLE IF NOT EXISTS kat_feature_flags (
    guild_id VARCHAR(32) NOT NULL,
    flag_key VARCHAR(80) NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    updated_by_discord_id VARCHAR(32),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, flag_key)
);
-- Compatibility guards (auto): kat_feature_flags
ALTER TABLE kat_feature_flags
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS flag_key VARCHAR(80),
    ADD COLUMN IF NOT EXISTS enabled BOOLEAN,
    ADD COLUMN IF NOT EXISTS updated_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS middleman_applications (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    applicant_discord_id VARCHAR(32) NOT NULL,
    character_screenshot_keys JSONB NOT NULL DEFAULT '[]'::jsonb,
    phone_number VARCHAR(32),
    deposit_amount BIGINT CHECK (deposit_amount IS NULL
                                  OR deposit_amount >= 0),
    deposit_proof_key TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    decided_by_discord_id VARCHAR(32),
    decision_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED'))
);
-- Compatibility guards (auto): middleman_applications
ALTER TABLE middleman_applications
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS applicant_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS character_screenshot_keys JSONB,
    ADD COLUMN IF NOT EXISTS phone_number VARCHAR(32),
    ADD COLUMN IF NOT EXISTS deposit_amount BIGINT,
    ADD COLUMN IF NOT EXISTS deposit_proof_key TEXT,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS decided_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS decision_reason TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS middlemen (
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    is_available BOOLEAN NOT NULL DEFAULT FALSE,
    is_suspended BOOLEAN NOT NULL DEFAULT FALSE,
    capacity INTEGER NOT NULL DEFAULT 1 CHECK (capacity >= 1),
    approved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, discord_user_id)
);
-- Compatibility guards (auto): middlemen
ALTER TABLE middlemen
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS is_available BOOLEAN,
    ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN,
    ADD COLUMN IF NOT EXISTS capacity INTEGER,
    ADD COLUMN IF NOT EXISTS approved_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS deals (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    buyer_discord_id VARCHAR(32) NOT NULL,
    seller_discord_id VARCHAR(32) NOT NULL,
    middleman_discord_id VARCHAR(32),
    category VARCHAR(30),
    listing_id BIGINT,
    amount BIGINT CHECK (amount IS NULL OR amount > 0),
    currency VARCHAR(20) NOT NULL DEFAULT 'INGAME',
    status VARCHAR(24) NOT NULL DEFAULT 'REQUESTED',
    ticket_channel_id VARCHAR(32),
    buyer_confirmed_at TIMESTAMPTZ,
    seller_confirmed_at TIMESTAMPTZ,
    middleman_confirmed_at TIMESTAMPTZ,
    staff_confirmed_at TIMESTAMPTZ,
    dispute_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    CHECK (status IN ('REQUESTED', 'OFFERED', 'ASSIGNED',
                      'DISPUTED', 'COMPLETED', 'CANCELLED')),
    CHECK (buyer_discord_id <> seller_discord_id)
);
-- Compatibility guards (auto): deals
ALTER TABLE deals
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS buyer_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS seller_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS middleman_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS category VARCHAR(30),
    ADD COLUMN IF NOT EXISTS listing_id BIGINT,
    ADD COLUMN IF NOT EXISTS amount BIGINT,
    ADD COLUMN IF NOT EXISTS currency VARCHAR(20),
    ADD COLUMN IF NOT EXISTS status VARCHAR(24),
    ADD COLUMN IF NOT EXISTS ticket_channel_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS buyer_confirmed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS seller_confirmed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS middleman_confirmed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS staff_confirmed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS dispute_reason TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS completed_at TIMESTAMPTZ;

-- One active deal per middleman, enforced by the database.
CREATE UNIQUE INDEX IF NOT EXISTS uq_deals_one_active_middleman
    ON deals (guild_id, middleman_discord_id)
    WHERE status = 'ASSIGNED' AND middleman_discord_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS deal_offers (
    id BIGSERIAL PRIMARY KEY,
    deal_id BIGINT NOT NULL REFERENCES deals (id),
    guild_id VARCHAR(32) NOT NULL,
    middleman_discord_id VARCHAR(32) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    expires_at TIMESTAMPTZ NOT NULL
        DEFAULT (NOW() + INTERVAL '5 minutes'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (status IN ('PENDING', 'ACCEPTED', 'DECLINED', 'EXPIRED'))
);
-- Compatibility guards (auto): deal_offers
ALTER TABLE deal_offers
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS deal_id BIGINT,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS middleman_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS deal_history (
    id BIGSERIAL PRIMARY KEY,
    deal_id BIGINT NOT NULL REFERENCES deals (id),
    actor_discord_id VARCHAR(32) NOT NULL,
    action_key VARCHAR(60) NOT NULL,
    note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): deal_history
ALTER TABLE deal_history
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS deal_id BIGINT,
    ADD COLUMN IF NOT EXISTS actor_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS action_key VARCHAR(60),
    ADD COLUMN IF NOT EXISTS note TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

-- Collateral recorded as LIABILITY only; no money movement.
CREATE TABLE IF NOT EXISTS collateral_ledger (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    middleman_discord_id VARCHAR(32) NOT NULL,
    amount BIGINT NOT NULL CHECK (amount <> 0),
    entry_type VARCHAR(30) NOT NULL,
    note TEXT,
    created_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (entry_type IN ('DEPOSIT_RECORDED', 'RETURN_RECORDED',
                          'ADJUSTMENT'))
);
-- Compatibility guards (auto): collateral_ledger
ALTER TABLE collateral_ledger
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS middleman_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS amount BIGINT,
    ADD COLUMN IF NOT EXISTS entry_type VARCHAR(30),
    ADD COLUMN IF NOT EXISTS note TEXT,
    ADD COLUMN IF NOT EXISTS created_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

COMMIT;
