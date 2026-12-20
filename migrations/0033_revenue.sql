-- V43: commercial revenue (plans disabled, no invented prices).
CREATE TABLE IF NOT EXISTS subscription_plans (
    plan_key VARCHAR(32) PRIMARY KEY,
    name VARCHAR(80) NOT NULL,
    price_inr_monthly BIGINT,
    is_enabled BOOLEAN NOT NULL DEFAULT FALSE
);
INSERT INTO subscription_plans (plan_key, name) VALUES
 ('FREE','Free'), ('COMMUNITY','Community'),
 ('BUSINESS','Business')
ON CONFLICT (plan_key) DO NOTHING;
CREATE TABLE IF NOT EXISTS revenue_ledger (
    id BIGSERIAL PRIMARY KEY,
    revenue_type VARCHAR(48) NOT NULL,
    guild_id VARCHAR(32),
    customer_discord_id VARCHAR(32),
    amount_inr BIGINT NOT NULL,
    payment_reference VARCHAR(120) UNIQUE,
    status VARCHAR(24) NOT NULL DEFAULT 'PENDING_VERIFICATION',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS server_subscriptions (
    guild_id VARCHAR(32) PRIMARY KEY,
    plan_key VARCHAR(32) NOT NULL DEFAULT 'FREE',
    status VARCHAR(24) NOT NULL DEFAULT 'ACTIVE',
    expires_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
SELECT 1;
