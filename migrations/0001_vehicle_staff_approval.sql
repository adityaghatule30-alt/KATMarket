-- KAT Market: Vehicle Listing Staff Approval System
-- Safe to run more than once. Additive only: no table, column,
-- constraint or record is dropped or deleted, and existing rows are
-- preserved.
--
-- Written against the existing Neon production schema:
--   staff_role_configs        guild_id, role_key (NOT NULL),
--                             discord_role_id (NOT NULL),
--                             display_name (NOT NULL),
--                             hierarchy_level, is_active
--   staff_role_permissions    guild_id, role_key (NOT NULL),
--                             permission_key, granted_by_discord_id,
--                             FK (guild_id, role_key)
--                               -> staff_role_configs
--   vehicle_listing_reviews   staff_discord_id (NOT NULL)
--   staff_permission_overrides effect ('ALLOW'/'DENY'),
--                             changed_by_discord_id
--
-- Newer columns (reviewer_discord_id, is_allowed,
-- configured_by_discord_id, ...) are added alongside the legacy
-- columns and backfilled from them, never instead of them.

BEGIN;

-- ------------------------------------------------------------
-- vehicle_listings: decision + Discord message references
-- ------------------------------------------------------------
ALTER TABLE vehicle_listings
    ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    ADD COLUMN IF NOT EXISTS reviewed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS rejection_reason TEXT,
    ADD COLUMN IF NOT EXISTS review_channel_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS review_message_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS public_channel_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS public_message_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

UPDATE vehicle_listings
SET status = 'PENDING'
WHERE status IS NULL;

ALTER TABLE vehicle_listings
    ALTER COLUMN status SET DEFAULT 'PENDING';

CREATE INDEX IF NOT EXISTS idx_vehicle_listings_guild_status
    ON vehicle_listings (guild_id, status);

CREATE INDEX IF NOT EXISTS idx_vehicle_listings_review_message
    ON vehicle_listings (review_message_id)
    WHERE review_message_id IS NOT NULL;

-- ------------------------------------------------------------
-- vehicle_listing_reviews: legacy staff_discord_id (NOT NULL)
-- plus reviewer_discord_id, kept identical by code + backfill
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vehicle_listing_reviews (
    id BIGSERIAL PRIMARY KEY,
    listing_id BIGINT NOT NULL
        REFERENCES vehicle_listings (id) ON DELETE RESTRICT,
    guild_id VARCHAR(32) NOT NULL,
    staff_discord_id VARCHAR(32) NOT NULL,
    reviewer_discord_id VARCHAR(32) NOT NULL,
    decision VARCHAR(20) NOT NULL
        CHECK (decision IN ('APPROVED', 'REJECTED')),
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): vehicle_listing_reviews
ALTER TABLE vehicle_listing_reviews
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS listing_id BIGINT,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS staff_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reviewer_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS decision VARCHAR(20),
    ADD COLUMN IF NOT EXISTS reason TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

ALTER TABLE vehicle_listing_reviews
    ADD COLUMN IF NOT EXISTS listing_id BIGINT,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS staff_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reviewer_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS decision VARCHAR(20),
    ADD COLUMN IF NOT EXISTS reason TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

UPDATE vehicle_listing_reviews
SET reviewer_discord_id = staff_discord_id
WHERE reviewer_discord_id IS NULL
  AND staff_discord_id IS NOT NULL;

UPDATE vehicle_listing_reviews
SET staff_discord_id = reviewer_discord_id
WHERE staff_discord_id IS NULL
  AND reviewer_discord_id IS NOT NULL;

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

-- The conditional UPDATE ... WHERE status = 'PENDING' in the bot is
-- the primary duplicate-decision guard; this unique index is the
-- database backstop. If it fails, duplicate final decisions already
-- exist and must be reviewed manually -- do not delete review
-- history to force it through.
CREATE UNIQUE INDEX IF NOT EXISTS uq_vehicle_listing_reviews_final_decision
    ON vehicle_listing_reviews (listing_id)
    WHERE decision IN ('APPROVED', 'REJECTED');

CREATE INDEX IF NOT EXISTS idx_vehicle_listing_reviews_guild
    ON vehicle_listing_reviews (guild_id, created_at DESC);

-- ------------------------------------------------------------
-- staff_role_configs: legacy role_key / display_name schema
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS staff_role_configs (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    role_key VARCHAR(64) NOT NULL,
    discord_role_id VARCHAR(32) NOT NULL,
    display_name VARCHAR(100) NOT NULL,
    hierarchy_level SMALLINT NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    configured_by_discord_id VARCHAR(32),
    created_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (guild_id, role_key)
);
-- Compatibility guards (auto): staff_role_configs
ALTER TABLE staff_role_configs
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS role_key VARCHAR(64),
    ADD COLUMN IF NOT EXISTS discord_role_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS display_name VARCHAR(100),
    ADD COLUMN IF NOT EXISTS hierarchy_level SMALLINT,
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN,
    ADD COLUMN IF NOT EXISTS configured_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

ALTER TABLE staff_role_configs
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS role_key VARCHAR(64),
    ADD COLUMN IF NOT EXISTS discord_role_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS display_name VARCHAR(100),
    ADD COLUMN IF NOT EXISTS hierarchy_level SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS configured_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

-- Backfill rows written before role_key/display_name were populated.
-- A per-role key keeps every existing row distinct and joinable.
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

-- ------------------------------------------------------------
-- staff_role_permissions: legacy role_key schema + existing FK
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS staff_role_permissions (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    role_key VARCHAR(64) NOT NULL,
    permission_key VARCHAR(64) NOT NULL,
    granted_by_discord_id VARCHAR(32),
    configured_by_discord_id VARCHAR(32),
    discord_role_id VARCHAR(32),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (guild_id, role_key, permission_key),
    FOREIGN KEY (guild_id, role_key)
        REFERENCES staff_role_configs (guild_id, role_key)
);
-- Compatibility guards (auto): staff_role_permissions
ALTER TABLE staff_role_permissions
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS role_key VARCHAR(64),
    ADD COLUMN IF NOT EXISTS permission_key VARCHAR(64),
    ADD COLUMN IF NOT EXISTS granted_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS configured_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_role_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

ALTER TABLE staff_role_permissions
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS role_key VARCHAR(64),
    ADD COLUMN IF NOT EXISTS permission_key VARCHAR(64),
    ADD COLUMN IF NOT EXISTS granted_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS configured_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_role_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

-- Backfill role_key / discord_role_id from the matching config row,
-- and keep granted_by / configured_by in sync both ways.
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

-- Preserve the existing (guild_id, role_key) foreign key. Add it
-- only when no such foreign key exists yet (fresh databases created
-- before this migration); never drop or replace an existing one.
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

-- ------------------------------------------------------------
-- staff_members registry
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS staff_members (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    staff_title VARCHAR(100),
    appointed_by_discord_id VARCHAR(32),
    appointed_at TIMESTAMPTZ,
    last_review_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): staff_members
ALTER TABLE staff_members
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS staff_title VARCHAR(100),
    ADD COLUMN IF NOT EXISTS appointed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS appointed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS last_review_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

ALTER TABLE staff_members
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS staff_title VARCHAR(100),
    ADD COLUMN IF NOT EXISTS appointed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS appointed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS last_review_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

-- Sync legacy staff_members status with is_active both ways.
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

-- ------------------------------------------------------------
-- staff_permission_overrides: legacy effect / changed_by schema,
-- is_allowed kept in sync so old records retain their meaning
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS staff_permission_overrides (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    permission_key VARCHAR(64) NOT NULL,
    effect VARCHAR(10) NOT NULL DEFAULT 'DENY'
        CHECK (effect IN ('ALLOW', 'DENY')),
    is_allowed BOOLEAN,
    changed_by_discord_id VARCHAR(32),
    configured_by_discord_id VARCHAR(32),
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (guild_id, discord_user_id, permission_key)
);
-- Compatibility guards (auto): staff_permission_overrides
ALTER TABLE staff_permission_overrides
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS permission_key VARCHAR(64),
    ADD COLUMN IF NOT EXISTS effect VARCHAR(10),
    ADD COLUMN IF NOT EXISTS is_allowed BOOLEAN,
    ADD COLUMN IF NOT EXISTS changed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS configured_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reason TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

ALTER TABLE staff_permission_overrides
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS permission_key VARCHAR(64),
    ADD COLUMN IF NOT EXISTS effect VARCHAR(10),
    ADD COLUMN IF NOT EXISTS is_allowed BOOLEAN,
    ADD COLUMN IF NOT EXISTS changed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS configured_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reason TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

-- Normalise legacy effect values, then sync effect <-> is_allowed
-- in both directions. A row with neither readable value becomes
-- DENY (fail closed) rather than silently allowing access.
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

CREATE UNIQUE INDEX IF NOT EXISTS uq_staff_permission_overrides_guild_user_key
    ON staff_permission_overrides (guild_id, discord_user_id, permission_key);

-- ------------------------------------------------------------
-- staff_audit_logs: columns already used by the marketplace cog
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS staff_audit_logs (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    actor_discord_id VARCHAR(32) NOT NULL,
    action_key VARCHAR(100) NOT NULL,
    target_type VARCHAR(50),
    target_id VARCHAR(64),
    reason TEXT,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): staff_audit_logs
ALTER TABLE staff_audit_logs
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS actor_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS action_key VARCHAR(100),
    ADD COLUMN IF NOT EXISTS target_type VARCHAR(50),
    ADD COLUMN IF NOT EXISTS target_id VARCHAR(64),
    ADD COLUMN IF NOT EXISTS reason TEXT,
    ADD COLUMN IF NOT EXISTS details JSONB,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

ALTER TABLE staff_audit_logs
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS actor_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS action_key VARCHAR(100),
    ADD COLUMN IF NOT EXISTS target_type VARCHAR(50),
    ADD COLUMN IF NOT EXISTS target_id VARCHAR(64),
    ADD COLUMN IF NOT EXISTS reason TEXT,
    ADD COLUMN IF NOT EXISTS details JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

CREATE INDEX IF NOT EXISTS idx_staff_audit_logs_target
    ON staff_audit_logs (target_type, target_id, created_at DESC);

-- ------------------------------------------------------------
-- Backfill review message IDs for listings submitted before this
-- migration, from the VEHICLE_SUBMITTED audit details, so pending
-- listings get their persistent buttons re-registered on startup.
-- ------------------------------------------------------------
UPDATE vehicle_listings AS vl
SET review_message_id = audit.details ->> 'review_message_id',
    review_channel_id = COALESCE(
        vl.review_channel_id,
        audit.details ->> 'review_channel_id'
    )
FROM staff_audit_logs AS audit
WHERE audit.action_key = 'VEHICLE_SUBMITTED'
  AND audit.target_type = 'VEHICLE_LISTING'
  AND audit.target_id = vl.id::text
  AND vl.review_message_id IS NULL
  AND audit.details ->> 'review_message_id' IS NOT NULL;

COMMIT;
