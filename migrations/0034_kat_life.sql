-- V44: KAT LIFE gamification.
CREATE TABLE IF NOT EXISTS life_quests (
    quest_key VARCHAR(48) PRIMARY KEY,
    title VARCHAR(160) NOT NULL,
    period VARCHAR(16) NOT NULL DEFAULT 'DAILY',
    target_count INTEGER NOT NULL DEFAULT 1,
    xp_reward INTEGER NOT NULL DEFAULT 10,
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE
);
INSERT INTO life_quests (quest_key, title, target_count) VALUES
 ('BROWSE_5','Browse five marketplace listings',5),
 ('CATALOGUE_3','View three vehicle catalogue entries',3),
 ('WISHLIST_1','Add a vehicle to your wishlist',1),
 ('SAFETY_GUIDE','Read the safety guide',1),
 ('EVENT_1','Participate in an approved event',1)
ON CONFLICT (quest_key) DO NOTHING;
CREATE TABLE IF NOT EXISTS life_quest_progress (
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    quest_key VARCHAR(48) NOT NULL,
    period_key VARCHAR(24) NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    rewarded_at TIMESTAMPTZ,
    PRIMARY KEY (guild_id, discord_user_id, quest_key, period_key)
);
CREATE TABLE IF NOT EXISTS life_seasons (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    starts_at TIMESTAMPTZ NOT NULL,
    ends_at TIMESTAMPTZ NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE TABLE IF NOT EXISTS life_collections (
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    collectible_key VARCHAR(64) NOT NULL,
    acquired_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, discord_user_id, collectible_key)
);
SELECT 1;
