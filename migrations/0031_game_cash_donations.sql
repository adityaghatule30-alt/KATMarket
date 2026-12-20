-- V41: game cash donations (separate from INR).
CREATE TABLE IF NOT EXISTS game_cash_donations (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    donor_discord_id VARCHAR(32) NOT NULL,
    player_name VARCHAR(120),
    ingame_id VARCHAR(64),
    game_server VARCHAR(64),
    amount_gc BIGINT NOT NULL CHECK (amount_gc > 0),
    is_anonymous BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(24) NOT NULL DEFAULT 'PENDING_VERIFICATION',
    reviewed_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
SELECT 1;
