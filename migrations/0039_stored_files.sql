-- V56: Backblaze B2 file metadata (binaries stay in B2).
CREATE TABLE IF NOT EXISTS stored_files (
    id BIGSERIAL PRIMARY KEY,
    object_key VARCHAR(512) NOT NULL UNIQUE,
    original_filename VARCHAR(255),
    mime_type VARCHAR(128),
    file_size BIGINT NOT NULL DEFAULT 0,
    uploader_discord_id VARCHAR(32),
    related_record_id VARCHAR(64),
    provider VARCHAR(32) NOT NULL DEFAULT 'backblaze-b2',
    bucket_name VARCHAR(128),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_stored_files_uploader
    ON stored_files (uploader_discord_id);
CREATE INDEX IF NOT EXISTS idx_stored_files_related
    ON stored_files (related_record_id);
SELECT 1;
