-- V33: verified trade reviews + emergency controls.
CREATE TABLE IF NOT EXISTS trade_reviews (
    id BIGSERIAL PRIMARY KEY,
    deal_id VARCHAR(32) NOT NULL,
    reviewer_discord_id VARCHAR(32) NOT NULL,
    reviewee_discord_id VARCHAR(32) NOT NULL,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'PUBLISHED',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (deal_id, reviewer_discord_id, reviewee_discord_id)
);
CREATE TABLE IF NOT EXISTS emergency_controls (
    control_key VARCHAR(48) PRIMARY KEY,
    is_paused BOOLEAN NOT NULL DEFAULT FALSE,
    changed_by VARCHAR(32),
    reason TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
INSERT INTO emergency_controls (control_key) VALUES
 ('MARKETPLACE_SUBMISSIONS'), ('TRANSACTIONS'),
 ('DEAL_ASSIGNMENTS'), ('NETWORK_SYNDICATION'),
 ('NOTIFICATIONS'), ('MAINTENANCE')
ON CONFLICT (control_key) DO NOTHING;
SELECT 1;
