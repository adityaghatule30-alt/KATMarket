-- V21: catalogue reference image metadata + history.
ALTER TABLE vehicle_catalogue ADD COLUMN IF NOT EXISTS
    reference_image_bucket VARCHAR(120);
ALTER TABLE vehicle_catalogue ADD COLUMN IF NOT EXISTS
    reference_image_mime VARCHAR(60);
ALTER TABLE vehicle_catalogue ADD COLUMN IF NOT EXISTS
    reference_image_size BIGINT;
ALTER TABLE vehicle_catalogue ADD COLUMN IF NOT EXISTS
    reference_image_updated_at TIMESTAMPTZ;
CREATE TABLE IF NOT EXISTS catalogue_image_history (
    id BIGSERIAL PRIMARY KEY,
    catalogue_id BIGINT NOT NULL REFERENCES vehicle_catalogue (id),
    object_key TEXT NOT NULL,
    mime_type VARCHAR(60),
    replaced_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
SELECT 1;
