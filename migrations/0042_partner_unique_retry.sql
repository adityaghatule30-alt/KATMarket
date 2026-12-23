-- V61: legacy partner tables may lack PK/unique on guild_id,
-- breaking ON CONFLICT (guild_id) in activation. Dedupe
-- keeping the newest row per guild, then add unique indexes.
DO $$
BEGIN
    IF to_regclass('public.partner_configurations') IS NOT NULL THEN
        DELETE FROM partner_configurations a
        USING partner_configurations b
        WHERE a.guild_id = b.guild_id AND a.ctid < b.ctid;
        CREATE UNIQUE INDEX IF NOT EXISTS
            uq_partner_configurations_guild
            ON partner_configurations (guild_id);
    END IF;
    IF to_regclass('public.partner_servers') IS NOT NULL THEN
        DELETE FROM partner_servers a
        USING partner_servers b
        WHERE a.guild_id = b.guild_id AND a.ctid < b.ctid;
        CREATE UNIQUE INDEX IF NOT EXISTS
            uq_partner_servers_guild
            ON partner_servers (guild_id);
    END IF;
END $$;
SELECT 1;
