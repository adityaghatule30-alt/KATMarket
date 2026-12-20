-- KAT Market V18: achievements + XP events (anti-farm, idempotent).

CREATE TABLE IF NOT EXISTS achievements (
    achievement_key VARCHAR(64) PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    description TEXT,
    icon VARCHAR(16) DEFAULT '🏅',
    criteria VARCHAR(160),
    xp_reward INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS user_achievements (
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    achievement_key VARCHAR(64) NOT NULL
        REFERENCES achievements (achievement_key),
    unlocked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, discord_user_id, achievement_key)
);

CREATE TABLE IF NOT EXISTS xp_events (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    source VARCHAR(64) NOT NULL,
    xp INTEGER NOT NULL CHECK (xp > 0),
    idempotency_key VARCHAR(160) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (guild_id, idempotency_key)
);

INSERT INTO achievements (achievement_key, name, description, icon,
    criteria, xp_reward) VALUES
('first_listing','First Listing','Submit your first listing.','🚗','1 listing submitted',50),
('first_verified_sale','First Verified Sale','Complete a verified sale.','✅','1 verified sale',200),
('marketplace_explorer','Marketplace Explorer','Browse the marketplace.','🧭','Open marketplace',25),
('wishlist_collector','Wishlist Collector','Add 5 wishlist entries.','⭐','5 wishlist entries',75),
('event_participant','Event Participant','Join an event.','🎮','1 event registration',75),
('event_champion','Event Champion','Win an event.','🏆','1 event win',250),
('community_regular','Community Regular','7-day daily streak.','🐱','7 daily claims',100),
('helpful_member','Helpful Member','Help the community.','🤝','Staff-awarded',100),
('catalogue_contributor','Catalogue Contributor','Contribute to catalogue.','📚','Staff-awarded',100),
('shop_collector','Shop Collector','Own 3 shop items.','🛒','3 inventory items',75)
ON CONFLICT (achievement_key) DO NOTHING;
