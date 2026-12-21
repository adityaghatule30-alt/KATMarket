-- V52: single-use admin invitation code (hash only).
CREATE TABLE IF NOT EXISTS admin_invitation_codes (
    id BIGSERIAL PRIMARY KEY,
    code_hash VARCHAR(64) NOT NULL UNIQUE,
    redeemed_at TIMESTAMPTZ,
    redeemed_by_discord_id VARCHAR(32),
    redeemed_guild_id VARCHAR(32),
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
INSERT INTO admin_invitation_codes (code_hash) VALUES
 ('5d35a0615353ab4e9e95b0ca0bb087d5c54b0cbda3e3c408bc9f0898b7a0ebfb')
ON CONFLICT (code_hash) DO NOTHING;
SELECT 1;
