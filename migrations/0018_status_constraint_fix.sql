-- V18.1 live fix: legacy connected_servers check constraint
-- rejected PENDING_SETUP (multi-server status). Widen it;
-- no data dropped.
ALTER TABLE connected_servers
    DROP CONSTRAINT IF EXISTS connected_servers_server_status_check;
ALTER TABLE connected_servers
    ADD CONSTRAINT connected_servers_server_status_check
    CHECK (server_status IN ('ACTIVE','PENDING_SETUP',
        'SUSPENDED','DISCONNECTED','INACTIVE','LEFT'));
CREATE INDEX IF NOT EXISTS idx_connected_servers_status
    ON connected_servers (server_status);
SELECT 1;
