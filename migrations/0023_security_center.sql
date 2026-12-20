-- V27: central security center additions.
CREATE TABLE IF NOT EXISTS security_alerts (
    id BIGSERIAL PRIMARY KEY,
    alert_type VARCHAR(60) NOT NULL,
    severity VARCHAR(16) NOT NULL DEFAULT 'MEDIUM',
    origin_guild_id VARCHAR(32),
    subject_discord_id VARCHAR(32),
    related_public_id VARCHAR(32),
    details TEXT,
    dedupe_key VARCHAR(200) UNIQUE,
    status VARCHAR(20) NOT NULL DEFAULT 'OPEN',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS security_case_notes (
    id BIGSERIAL PRIMARY KEY,
    report_id BIGINT NOT NULL,
    author_discord_id VARCHAR(32) NOT NULL,
    note TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS security_audit (
    id BIGSERIAL PRIMARY KEY,
    actor_discord_id VARCHAR(32),
    guild_id VARCHAR(32),
    action VARCHAR(80) NOT NULL,
    target_type VARCHAR(40),
    target_id VARCHAR(64),
    old_state TEXT,
    new_state TEXT,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_security_alerts_status
    ON security_alerts (status, created_at DESC);
SELECT 1;
