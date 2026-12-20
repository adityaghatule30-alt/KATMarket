-- KAT Market: legacy staff-schema compatibility backfill.
--
-- For databases that applied an earlier draft of migration 0001
-- (which added reviewer_discord_id / is_allowed /
-- configured_by_discord_id without populating the legacy
-- role_key, display_name, staff_discord_id, effect and
-- changed_by_discord_id columns). On a database that ran the
-- corrected 0001 this file is an idempotent no-op backfill.
--
-- Additive only: nothing is dropped or deleted, existing records
-- and constraints are preserved, and legacy values are synced in
-- both directions so old records retain their meaning.

BEGIN;

-- staff_role_configs: legacy required columns
ALTER TABLE staff_role_configs
    ADD COLUMN IF NOT EXISTS role_key VARCHAR(64),
    ADD COLUMN IF NOT EXISTS display_name VARCHAR(100),
    ADD COLUMN IF NOT EXISTS hierarchy_level SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS configured_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

UPDATE staff_role_configs
SET role_key = 'VEHICLE_REVIEWER_' || discord_role_id
WHERE role_key IS NULL
  AND discord_role_id IS NOT NULL;

UPDATE staff_role_configs
SET display_name = 'Vehicle Reviewer'
WHERE display_name IS NULL;

UPDATE staff_role_configs
SET created_by_discord_id = configured_by_discord_id
WHERE created_by_discord_id IS NULL;

UPDATE staff_role_configs
SET hierarchy_level = 0
WHERE hierarchy_level IS NULL;

ALTER TABLE staff_role_configs
    ALTER COLUMN role_key SET NOT NULL,
    ALTER COLUMN display_name SET NOT NULL,
    ALTER COLUMN hierarchy_level SET DEFAULT 0,
    ALTER COLUMN hierarchy_level SET NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_staff_role_configs_guild_role_key
    ON staff_role_configs (guild_id, role_key);

-- staff_role_permissions: legacy role_key + granted_by, FK preserved
ALTER TABLE staff_role_permissions
    ADD COLUMN IF NOT EXISTS role_key VARCHAR(64),
    ADD COLUMN IF NOT EXISTS granted_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS configured_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_role_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

UPDATE staff_role_permissions AS permission
SET role_key = config.role_key
FROM staff_role_configs AS config
WHERE permission.role_key IS NULL
  AND permission.discord_role_id IS NOT NULL
  AND config.guild_id = permission.guild_id
  AND config.discord_role_id = permission.discord_role_id;

UPDATE staff_role_permissions AS permission
SET discord_role_id = config.discord_role_id
FROM staff_role_configs AS config
WHERE permission.discord_role_id IS NULL
  AND permission.role_key IS NOT NULL
  AND config.guild_id = permission.guild_id
  AND config.role_key = permission.role_key;

UPDATE staff_role_permissions
SET granted_by_discord_id = configured_by_discord_id
WHERE granted_by_discord_id IS NULL
  AND configured_by_discord_id IS NOT NULL;

UPDATE staff_role_permissions
SET configured_by_discord_id = granted_by_discord_id
WHERE configured_by_discord_id IS NULL
  AND granted_by_discord_id IS NOT NULL;

ALTER TABLE staff_role_permissions
    ALTER COLUMN role_key SET NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_staff_role_permissions_guild_role_key_perm
    ON staff_role_permissions (guild_id, role_key, permission_key);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'staff_role_permissions'::regclass
          AND confrelid = 'staff_role_configs'::regclass
          AND contype = 'f'
    ) THEN
        ALTER TABLE staff_role_permissions
            ADD CONSTRAINT fk_staff_role_permissions_role_config
            FOREIGN KEY (guild_id, role_key)
            REFERENCES staff_role_configs (guild_id, role_key);
    END IF;
END $$;

-- vehicle_listing_reviews: legacy staff_discord_id kept identical
-- to reviewer_discord_id
ALTER TABLE vehicle_listing_reviews
    ADD COLUMN IF NOT EXISTS staff_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reviewer_discord_id VARCHAR(32);

UPDATE vehicle_listing_reviews
SET reviewer_discord_id = staff_discord_id
WHERE reviewer_discord_id IS NULL
  AND staff_discord_id IS NOT NULL;

UPDATE vehicle_listing_reviews
SET staff_discord_id = reviewer_discord_id
WHERE staff_discord_id IS NULL
  AND reviewer_discord_id IS NOT NULL;

ALTER TABLE vehicle_listing_reviews
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32);

-- Backfill review guild_id from the listing (the legacy reviews
-- table originally has no guild_id column).
UPDATE vehicle_listing_reviews AS review
SET guild_id = listing.guild_id
FROM vehicle_listings AS listing
WHERE review.guild_id IS NULL
  AND listing.id = review.listing_id;

ALTER TABLE vehicle_listing_reviews
    ALTER COLUMN staff_discord_id SET NOT NULL,
    ALTER COLUMN reviewer_discord_id SET NOT NULL;

-- staff_members legacy status / title / appointment columns
ALTER TABLE staff_members
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS staff_title VARCHAR(100),
    ADD COLUMN IF NOT EXISTS appointed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS appointed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS last_review_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

UPDATE staff_members
SET status = CASE WHEN is_active THEN 'ACTIVE' ELSE 'INACTIVE' END
WHERE status IS NULL;

UPDATE staff_members
SET is_active = (UPPER(status) = 'ACTIVE')
WHERE status IS NOT NULL;

ALTER TABLE staff_members
    ALTER COLUMN status SET DEFAULT 'ACTIVE',
    ALTER COLUMN status SET NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_staff_members_guild_user
    ON staff_members (guild_id, discord_user_id);

-- staff_permission_overrides: legacy effect / changed_by synced
-- with is_allowed / configured_by in both directions
ALTER TABLE staff_permission_overrides
    ADD COLUMN IF NOT EXISTS effect VARCHAR(10),
    ADD COLUMN IF NOT EXISTS is_allowed BOOLEAN,
    ADD COLUMN IF NOT EXISTS changed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS configured_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reason TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

UPDATE staff_permission_overrides
SET effect = UPPER(TRIM(effect))
WHERE effect IS NOT NULL
  AND UPPER(TRIM(effect)) IN ('ALLOW', 'DENY');

UPDATE staff_permission_overrides
SET is_allowed = (effect = 'ALLOW')
WHERE is_allowed IS NULL
  AND effect IN ('ALLOW', 'DENY');

UPDATE staff_permission_overrides
SET effect = CASE WHEN is_allowed THEN 'ALLOW' ELSE 'DENY' END
WHERE (effect IS NULL OR effect NOT IN ('ALLOW', 'DENY'))
  AND is_allowed IS NOT NULL;

UPDATE staff_permission_overrides
SET effect = 'DENY',
    is_allowed = FALSE
WHERE effect IS NULL
   OR effect NOT IN ('ALLOW', 'DENY');

UPDATE staff_permission_overrides
SET changed_by_discord_id = configured_by_discord_id
WHERE changed_by_discord_id IS NULL
  AND configured_by_discord_id IS NOT NULL;

UPDATE staff_permission_overrides
SET configured_by_discord_id = changed_by_discord_id
WHERE configured_by_discord_id IS NULL
  AND changed_by_discord_id IS NOT NULL;

ALTER TABLE staff_permission_overrides
    ALTER COLUMN effect SET DEFAULT 'DENY',
    ALTER COLUMN effect SET NOT NULL;

COMMIT;
