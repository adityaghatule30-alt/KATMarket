-- V54: .owner partner command system metadata.
ALTER TABLE partner_configurations
    ADD COLUMN IF NOT EXISTS category_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS last_repair_at TIMESTAMPTZ;
SELECT 1;
