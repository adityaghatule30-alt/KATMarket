-- KAT Market queue delivery metadata + price constraints.
-- Additive and idempotent; nothing dropped or deleted.
--
-- total_attempts preserves full retry history when authorised staff
-- manually reset an exhausted FAILED action. delivered_at /
-- delivery_message_id record Discord delivery metadata when
-- available. Delivery is at-least-once, not exactly-once.

BEGIN;

ALTER TABLE discord_action_queue
    ADD COLUMN IF NOT EXISTS total_attempts INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS delivered_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS delivery_message_id VARCHAR(32);

UPDATE discord_action_queue
SET total_attempts = attempts
WHERE total_attempts < attempts;

-- Production positive-price constraints, added NOT VALID so legacy
-- rows are never deleted or rewritten; new/updated rows are enforced.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'vehicle_listings_state_price_positive'
    ) THEN
        ALTER TABLE vehicle_listings
            ADD CONSTRAINT vehicle_listings_state_price_positive
            CHECK (state_price > 0) NOT VALID;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'vehicle_listings_asking_price_positive'
    ) THEN
        ALTER TABLE vehicle_listings
            ADD CONSTRAINT vehicle_listings_asking_price_positive
            CHECK (asking_price > 0) NOT VALID;
    END IF;
END $$;

COMMIT;
