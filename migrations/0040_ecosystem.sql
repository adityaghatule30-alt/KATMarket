-- V57 Stage 1: ecosystem tables (intelligence, vehicles, AI).
ALTER TABLE partner_activation_codes
    ADD COLUMN IF NOT EXISTS bound_user_discord_id VARCHAR(32);

DO $$ BEGIN
    CREATE EXTENSION IF NOT EXISTS vector;
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'pgvector unavailable; JSONB embeddings used';
END $$;

CREATE TABLE IF NOT EXISTS news_sources (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(160) NOT NULL,
    url TEXT NOT NULL UNIQUE,
    platform VARCHAR(40),
    trust_status VARCHAR(24) NOT NULL DEFAULT 'UNVERIFIED',
    is_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (trust_status IN
        ('OFFICIAL','CONFIRMED','COMMUNITY','UNVERIFIED',
         'REJECTED'))
);
CREATE TABLE IF NOT EXISTS news_items (
    id BIGSERIAL PRIMARY KEY,
    source_id BIGINT REFERENCES news_sources(id),
    category VARCHAR(40) NOT NULL DEFAULT 'Official News',
    title TEXT NOT NULL,
    summary TEXT,
    source_url TEXT,
    media_object_key TEXT,
    verification_status VARCHAR(24) NOT NULL
        DEFAULT 'UNVERIFIED',
    content_hash VARCHAR(64) UNIQUE,
    published_at TIMESTAMPTZ,
    reviewed_by_discord_id VARCHAR(32),
    is_published BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (verification_status IN
        ('OFFICIAL','CONFIRMED','COMMUNITY','UNVERIFIED',
         'REJECTED'))
);
CREATE TABLE IF NOT EXISTS vehicles (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(160) NOT NULL,
    category VARCHAR(60),
    game_server VARCHAR(60),
    state_price BIGINT,
    status VARCHAR(24) NOT NULL DEFAULT 'ACTIVE',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS vehicle_images (
    id BIGSERIAL PRIMARY KEY,
    vehicle_id BIGINT NOT NULL REFERENCES vehicles(id),
    object_key TEXT NOT NULL,
    angle VARCHAR(60),
    colour VARCHAR(60),
    embedding JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS ai_knowledge (
    id BIGSERIAL PRIMARY KEY,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    source_url TEXT,
    embedding JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
INSERT INTO news_sources (name, url, platform, trust_status)
VALUES
 ('Grand RP Telegram','https://t.me/grandroleplay',
  'telegram','UNVERIFIED'),
 ('Grand Mobile VK','https://vk.com/grandmobile',
  'vk','UNVERIFIED'),
 ('Grand Mobile Discord','https://discord.gg/6pxsbr64hn',
  'discord','UNVERIFIED'),
 ('Grand Mobile YouTube',
  'https://www.youtube.com/channel/UCXBEpDILUCwo-0O0gmW0T-g',
  'youtube','UNVERIFIED'),
 ('Grand Mobile Play Store',
  'https://play.google.com/store/apps/details?id=com.grand.launcher',
  'play','UNVERIFIED'),
 ('Grand Mobile Community Telegram',
  'https://t.me/grandmobile_community','telegram','COMMUNITY')
ON CONFLICT (url) DO NOTHING;
SELECT 1;
