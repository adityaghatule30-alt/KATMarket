-- Milestone D: Security Center.
-- A report NEVER establishes guilt: public scammer data only comes
-- from staff-CONFIRMED cases. Reporter identity stays private.

BEGIN;

CREATE TABLE IF NOT EXISTS scam_reports (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    reporter_discord_id VARCHAR(32) NOT NULL,
    accused_discord_id VARCHAR(32),
    accused_username VARCHAR(160),
    ingame_name VARCHAR(160),
    ingame_id VARCHAR(64),
    category VARCHAR(60) NOT NULL,
    description TEXT NOT NULL,
    incident_date DATE,
    related_listing_id BIGINT,
    related_transaction_id BIGINT,
    status VARCHAR(24) NOT NULL DEFAULT 'REPORTED',
    assigned_staff_id VARCHAR(32),
    decided_by_discord_id VARCHAR(32),
    decision_reason TEXT,
    decided_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (status IN ('REPORTED', 'UNDER_INVESTIGATION',
                      'CONFIRMED', 'REJECTED', 'CLEARED'))
);
-- Compatibility guards (auto): scam_reports
ALTER TABLE scam_reports
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reporter_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS accused_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS accused_username VARCHAR(160),
    ADD COLUMN IF NOT EXISTS ingame_name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS ingame_id VARCHAR(64),
    ADD COLUMN IF NOT EXISTS category VARCHAR(60),
    ADD COLUMN IF NOT EXISTS description TEXT,
    ADD COLUMN IF NOT EXISTS incident_date DATE,
    ADD COLUMN IF NOT EXISTS related_listing_id BIGINT,
    ADD COLUMN IF NOT EXISTS related_transaction_id BIGINT,
    ADD COLUMN IF NOT EXISTS status VARCHAR(24),
    ADD COLUMN IF NOT EXISTS assigned_staff_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS decided_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS decision_reason TEXT,
    ADD COLUMN IF NOT EXISTS decided_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_scam_reports_accused
    ON scam_reports (guild_id, accused_discord_id, status);
CREATE INDEX IF NOT EXISTS idx_scam_reports_ingame
    ON scam_reports (guild_id, ingame_id, status);
CREATE INDEX IF NOT EXISTS idx_scam_reports_status
    ON scam_reports (guild_id, status, created_at);

CREATE TABLE IF NOT EXISTS scam_report_evidence (
    id BIGSERIAL PRIMARY KEY,
    report_id BIGINT NOT NULL REFERENCES scam_reports (id),
    submitted_by_discord_id VARCHAR(32) NOT NULL,
    bucket_name VARCHAR(100) NOT NULL,
    object_key TEXT NOT NULL,
    original_filename VARCHAR(255),
    content_type VARCHAR(100),
    file_size_bytes BIGINT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): scam_report_evidence
ALTER TABLE scam_report_evidence
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS report_id BIGINT,
    ADD COLUMN IF NOT EXISTS submitted_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS bucket_name VARCHAR(100),
    ADD COLUMN IF NOT EXISTS object_key TEXT,
    ADD COLUMN IF NOT EXISTS original_filename VARCHAR(255),
    ADD COLUMN IF NOT EXISTS content_type VARCHAR(100),
    ADD COLUMN IF NOT EXISTS file_size_bytes BIGINT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS scam_case_history (
    id BIGSERIAL PRIMARY KEY,
    report_id BIGINT NOT NULL REFERENCES scam_reports (id),
    actor_discord_id VARCHAR(32) NOT NULL,
    action_key VARCHAR(60) NOT NULL,
    previous_status VARCHAR(24),
    new_status VARCHAR(24),
    note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Compatibility guards (auto): scam_case_history
ALTER TABLE scam_case_history
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS report_id BIGINT,
    ADD COLUMN IF NOT EXISTS actor_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS action_key VARCHAR(60),
    ADD COLUMN IF NOT EXISTS previous_status VARCHAR(24),
    ADD COLUMN IF NOT EXISTS new_status VARCHAR(24),
    ADD COLUMN IF NOT EXISTS note TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS scam_appeals (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    report_id BIGINT NOT NULL REFERENCES scam_reports (id),
    appellant_discord_id VARCHAR(32) NOT NULL,
    reason TEXT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    decided_by_discord_id VARCHAR(32),
    decision_reason TEXT,
    decided_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (status IN ('PENDING', 'UPHELD', 'OVERTURNED'))
);
-- Compatibility guards (auto): scam_appeals
ALTER TABLE scam_appeals
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS report_id BIGINT,
    ADD COLUMN IF NOT EXISTS appellant_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS reason TEXT,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS decided_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS decision_reason TEXT,
    ADD COLUMN IF NOT EXISTS decided_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS kat_intel_submissions (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    submitter_discord_id VARCHAR(32) NOT NULL,
    related_report_id BIGINT REFERENCES scam_reports (id),
    subject_discord_id VARCHAR(32),
    subject_ingame_name VARCHAR(160),
    subject_ingame_id VARCHAR(64),
    note TEXT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    reviewed_by_discord_id VARCHAR(32),
    review_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (status IN ('PENDING', 'ACCEPTED', 'REJECTED'))
);
-- Compatibility guards (auto): kat_intel_submissions
ALTER TABLE kat_intel_submissions
    ADD COLUMN IF NOT EXISTS id BIGSERIAL,
    ADD COLUMN IF NOT EXISTS guild_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS submitter_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS related_report_id BIGINT,
    ADD COLUMN IF NOT EXISTS subject_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS subject_ingame_name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS subject_ingame_id VARCHAR(64),
    ADD COLUMN IF NOT EXISTS note TEXT,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS reviewed_by_discord_id VARCHAR(32),
    ADD COLUMN IF NOT EXISTS review_note TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;

COMMIT;
