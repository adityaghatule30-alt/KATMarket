-- V42: premium listing campaigns.
CREATE TABLE IF NOT EXISTS premium_packages (
    id BIGSERIAL PRIMARY KEY,
    package_key VARCHAR(48) UNIQUE NOT NULL,
    name VARCHAR(120) NOT NULL,
    price_inr BIGINT,
    duration_days INTEGER NOT NULL DEFAULT 7,
    is_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
INSERT INTO premium_packages (package_key, name) VALUES
 ('FEATURED','Featured'), ('PREMIUM','Premium'),
 ('NETWORK_FEATURED','Network Featured'),
 ('SPOTLIGHT','Spotlight')
ON CONFLICT (package_key) DO NOTHING;
CREATE TABLE IF NOT EXISTS premium_campaigns (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    seller_discord_id VARCHAR(32) NOT NULL,
    listing_id BIGINT NOT NULL,
    package_key VARCHAR(48) NOT NULL,
    amount_inr BIGINT,
    payment_reference VARCHAR(120) UNIQUE,
    status VARCHAR(24) NOT NULL DEFAULT 'PENDING_PAYMENT',
    starts_at TIMESTAMPTZ,
    expires_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
SELECT 1;
