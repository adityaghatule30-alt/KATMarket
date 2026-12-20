-- V28: global creator + authorised server owners.
CREATE TABLE IF NOT EXISTS server_applications (
    id BIGSERIAL PRIMARY KEY,
    applicant_discord_id VARCHAR(32) NOT NULL,
    applicant_username VARCHAR(120),
    guild_id VARCHAR(32) NOT NULL,
    guild_name VARCHAR(200),
    description TEXT,
    purpose TEXT,
    community_size INTEGER,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    reviewed_by VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS authorized_server_owners (
    guild_id VARCHAR(32) PRIMARY KEY,
    guild_name VARCHAR(200),
    owner_discord_id VARCHAR(32) NOT NULL,
    application_id BIGINT,
    approved_by VARCHAR(32),
    status VARCHAR(24) NOT NULL DEFAULT 'ACTIVE',
    approved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_verified_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS server_delegations (
    guild_id VARCHAR(32) NOT NULL,
    user_discord_id VARCHAR(32) NOT NULL,
    permission VARCHAR(48) NOT NULL,
    granted_by VARCHAR(32) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, user_discord_id, permission)
);
CREATE TABLE IF NOT EXISTS owner_transfers (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    from_discord_id VARCHAR(32) NOT NULL,
    to_discord_id VARCHAR(32) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    approved_by VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
SELECT 1;
