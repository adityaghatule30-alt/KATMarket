-- V38: central scammer registry.
CREATE TABLE IF NOT EXISTS scammer_registry (
    id BIGSERIAL PRIMARY KEY,
    case_id BIGINT NOT NULL UNIQUE,
    accused_discord_id VARCHAR(32),
    ingame_name VARCHAR(120),
    category VARCHAR(64),
    public_explanation TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'CONFIRMED',
    confirmed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
SELECT 1;
