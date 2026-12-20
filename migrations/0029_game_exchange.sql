-- V39: KAT Coins -> Grand Mobile GC exchange (gated OFF).
CREATE TABLE IF NOT EXISTS game_exchanges (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    user_discord_id VARCHAR(32) NOT NULL,
    player_name VARCHAR(120) NOT NULL,
    ingame_id VARCHAR(64) NOT NULL,
    game_server VARCHAR(64) NOT NULL,
    kat_coins BIGINT NOT NULL CHECK (kat_coins > 0),
    gc_amount BIGINT NOT NULL CHECK (gc_amount > 0),
    rate_gc_per_coin INTEGER NOT NULL DEFAULT 100,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    staff_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);
INSERT INTO emergency_controls (control_key, is_paused)
VALUES ('GAME_EXCHANGE', TRUE)
ON CONFLICT (control_key) DO NOTHING;
SELECT 1;
