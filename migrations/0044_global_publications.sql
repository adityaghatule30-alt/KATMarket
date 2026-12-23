CREATE TABLE IF NOT EXISTS global_listing_publications (
    id BIGSERIAL PRIMARY KEY,
    listing_id BIGINT NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    destination_guild_id TEXT NOT NULL,
    destination_channel_id TEXT,
    message_id TEXT,
    status TEXT NOT NULL DEFAULT 'PENDING',
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (listing_id, category, destination_guild_id)
);
CREATE INDEX IF NOT EXISTS idx_global_pub_listing
    ON global_listing_publications(listing_id);
