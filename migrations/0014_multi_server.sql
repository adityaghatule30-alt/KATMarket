-- KAT Market V14: multi-server support.
-- Additive, idempotent. Creates server registry/config tables when a
-- fresh database lacks the legacy ones; never drops anything.

CREATE TABLE IF NOT EXISTS connected_servers (
    guild_id VARCHAR(32) PRIMARY KEY,
    guild_name VARCHAR(160),
    guild_icon_hash VARCHAR(128),
    owner_discord_id VARCHAR(32),
    approximate_member_count INTEGER,
    server_status VARCHAR(32) NOT NULL DEFAULT 'PENDING_SETUP',
    registered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ,
    disconnected_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE connected_servers ADD COLUMN IF NOT EXISTS guild_name VARCHAR(160);
ALTER TABLE connected_servers ADD COLUMN IF NOT EXISTS guild_icon_hash VARCHAR(128);
ALTER TABLE connected_servers ADD COLUMN IF NOT EXISTS owner_discord_id VARCHAR(32);
ALTER TABLE connected_servers ADD COLUMN IF NOT EXISTS approximate_member_count INTEGER;
ALTER TABLE connected_servers ADD COLUMN IF NOT EXISTS server_status VARCHAR(32) DEFAULT 'PENDING_SETUP';
ALTER TABLE connected_servers ADD COLUMN IF NOT EXISTS registered_at TIMESTAMPTZ DEFAULT NOW();
ALTER TABLE connected_servers ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ;
ALTER TABLE connected_servers ADD COLUMN IF NOT EXISTS disconnected_at TIMESTAMPTZ;
ALTER TABLE connected_servers ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW();
ALTER TABLE connected_servers ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();

CREATE TABLE IF NOT EXISTS server_access_control (
    guild_id VARCHAR(32) PRIMARY KEY,
    is_suspended BOOLEAN NOT NULL DEFAULT FALSE,
    suspended_reason TEXT,
    suspended_by_discord_id VARCHAR(32),
    suspended_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE server_access_control ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN DEFAULT FALSE;
ALTER TABLE server_access_control ADD COLUMN IF NOT EXISTS suspended_reason TEXT;
ALTER TABLE server_access_control ADD COLUMN IF NOT EXISTS suspended_by_discord_id VARCHAR(32);
ALTER TABLE server_access_control ADD COLUMN IF NOT EXISTS suspended_at TIMESTAMPTZ;
ALTER TABLE server_access_control ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW();
ALTER TABLE server_access_control ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();

CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id VARCHAR(32) PRIMARY KEY,
    guild_name VARCHAR(160),
    owner_discord_id VARCHAR(32),
    display_name VARCHAR(160),
    description TEXT,
    logo_url TEXT,
    language VARCHAR(16) NOT NULL DEFAULT 'en',
    timezone VARCHAR(64) NOT NULL DEFAULT 'Asia/Kolkata',
    currency_display VARCHAR(32) NOT NULL DEFAULT 'KAT Coins',
    settings JSONB NOT NULL DEFAULT '{}'::jsonb,
    setup_completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS guild_name VARCHAR(160);
ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS owner_discord_id VARCHAR(32);
ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS display_name VARCHAR(160);
ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS description TEXT;
ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS logo_url TEXT;
ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS language VARCHAR(16) DEFAULT 'en';
ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS timezone VARCHAR(64) DEFAULT 'Asia/Kolkata';
ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS currency_display VARCHAR(32) DEFAULT 'KAT Coins';
ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS settings JSONB DEFAULT '{}'::jsonb;
ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS setup_completed_at TIMESTAMPTZ;
ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW();
ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();

CREATE TABLE IF NOT EXISTS server_channel_bindings (
    guild_id VARCHAR(32) NOT NULL,
    channel_key VARCHAR(64) NOT NULL,
    discord_channel_id VARCHAR(32) NOT NULL,
    channel_type VARCHAR(16) NOT NULL DEFAULT 'TEXT',
    is_required BOOLEAN NOT NULL DEFAULT FALSE,
    configured_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, channel_key)
);
ALTER TABLE server_channel_bindings ADD COLUMN IF NOT EXISTS channel_type VARCHAR(16) DEFAULT 'TEXT';
ALTER TABLE server_channel_bindings ADD COLUMN IF NOT EXISTS is_required BOOLEAN DEFAULT FALSE;
ALTER TABLE server_channel_bindings ADD COLUMN IF NOT EXISTS configured_by_discord_id VARCHAR(32);
ALTER TABLE server_channel_bindings ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW();
ALTER TABLE server_channel_bindings ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();

CREATE TABLE IF NOT EXISTS server_install_events (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    event_type VARCHAR(64) NOT NULL,
    event_details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE server_install_events ADD COLUMN IF NOT EXISTS event_details JSONB DEFAULT '{}'::jsonb;
ALTER TABLE server_install_events ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW();
CREATE INDEX IF NOT EXISTS idx_server_install_events_guild
    ON server_install_events (guild_id, created_at DESC);

CREATE TABLE IF NOT EXISTS server_feature_toggles (
    guild_id VARCHAR(32) NOT NULL,
    feature_key VARCHAR(64) NOT NULL,
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, feature_key)
);

CREATE TABLE IF NOT EXISTS kat_global_settings (
    setting_key VARCHAR(64) PRIMARY KEY,
    setting_value JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_by_discord_id VARCHAR(32),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS kat_global_admins (
    discord_id VARCHAR(32) PRIMARY KEY,
    added_by_discord_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Guild indexes on every guild-owned table that exists in this DB.
DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'vehicle_listings','marketplace_listings','wishlist_entries',
        'security_reports','middleman_applications','deals',
        'coin_wallets','coin_ledger','donations','advertisements',
        'support_reports','events','event_participants',
        'partner_servers','staff_audit_logs','discord_action_queue',
        'staff_role_configs','staff_role_permissions',
        'staff_permission_overrides','vehicle_catalogue'
    ] LOOP
        IF EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = t
              AND column_name = 'guild_id'
        ) THEN
            EXECUTE format(
                'CREATE INDEX IF NOT EXISTS %I ON %I (guild_id)',
                'idx_' || t || '_guild', t);
        END IF;
    END LOOP;
END $$;
