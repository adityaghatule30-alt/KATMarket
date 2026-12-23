-- V68: guild-scoped server rules knowledge base.
CREATE TABLE IF NOT EXISTS rules_documents (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    title TEXT NOT NULL,
    source_name TEXT,
    content_hash VARCHAR(64) NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    indexing_status VARCHAR(24) NOT NULL DEFAULT 'INDEXED',
    object_key TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (guild_id, content_hash)
);
CREATE TABLE IF NOT EXISTS rules_chunks (
    id BIGSERIAL PRIMARY KEY,
    document_id BIGINT NOT NULL
        REFERENCES rules_documents(id) ON DELETE CASCADE,
    guild_id VARCHAR(32) NOT NULL,
    category TEXT,
    rule_number VARCHAR(80),
    title TEXT,
    content TEXT NOT NULL,
    punishment TEXT,
    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    embedding JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_rules_chunks_guild
    ON rules_chunks (guild_id);
SELECT 1;
