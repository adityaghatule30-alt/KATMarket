"""Multi-server platform service (V14).

One bot, many guilds. Every record is guild-scoped; guild identity is
always derived from the Discord interaction by callers, never trusted
from user input. Global owner authority is separate from per-server
administration and does not grant access to private member data.
"""

import json
import os
import re
from typing import Any, Dict, List, Optional

FEATURES = (
    "MARKETPLACE", "CARS", "SKINS", "HOUSES", "BUSINESSES",
    "OTHER_ITEMS", "CATALOGUE", "WISHLIST", "SECURITY_CENTER",
    "MIDDLEMAN", "KAT_COINS", "EVENTS", "PARTNER_NETWORK",
    "SUPPORT", "COMMUNITY_HUB", "DONATIONS", "ADVERTISEMENTS",
    "KAT_AI", "WHATSAPP",
)
# Safe defaults: everything on except integrations needing credentials.
FEATURE_DEFAULTS = {key: True for key in FEATURES}
FEATURE_DEFAULTS["WHATSAPP"] = False

CHANNEL_KEYS = (
    "MARKETPLACE_LISTINGS", "VEHICLE_REVIEW", "VEHICLE_LISTINGS",
    "SKIN_LISTINGS", "PROPERTY_LISTINGS", "BUSINESS_LISTINGS",
    "OTHER_LISTINGS", "SUPPORT_TICKETS", "DONATION_ANNOUNCEMENTS",
    "ADVERTISEMENT_PUBLICATION", "EVENTS", "SECURITY_REPORTS",
    "PARTNER_ANNOUNCEMENTS", "GENERAL_NOTIFICATIONS",
)

# Top-level slash command -> feature it belongs to (guard in tree).
COMMAND_FEATURES = {
    "market": "MARKETPLACE", "catalogue": "CATALOGUE",
    "wishlist": "WISHLIST", "security": "SECURITY_CENTER",
    "middleman": "MIDDLEMAN", "coins": "KAT_COINS",
    "events": "EVENTS", "kat-partner": "PARTNER_NETWORK",
    "support": "SUPPORT", "community": "COMMUNITY_HUB",
    "ask": "KAT_AI", "kat-ai": "KAT_AI",
}

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def storage_key(guild_id: int, kind: str, record_id: Any,
                filename: str) -> str:
    """Guild-namespaced object key; filename sanitised, no traversal."""
    if kind not in ("listings", "tickets", "donations",
                    "advertisements", "events", "evidence"):
        raise ValueError("Unknown storage kind.")
    safe_name = _SAFE.sub("_", str(filename).split("/")[-1]) or "file"
    return (f"guilds/{int(guild_id)}/{kind}/"
            f"{int(record_id)}/{safe_name}")


async def is_global_owner(pool, discord_id: int) -> bool:
    env_owner = os.getenv("KAT_OWNER_DISCORD_ID", "").strip()
    if env_owner and str(discord_id) == env_owner:
        return True
    async with pool.acquire() as connection:
        row = await connection.fetchval(
            "SELECT 1 FROM kat_global_admins WHERE discord_id = $1",
            str(discord_id))
    return row is not None


async def register_guild(pool, *, guild_id: int, guild_name: str,
                         owner_discord_id: Optional[int] = None,
                         member_count: Optional[int] = None,
                         icon_hash: Optional[str] = None,
                         event_type: str = "BOT_ADDED") -> Dict[str, Any]:
    """Idempotent registration; new guilds start PENDING_SETUP,
    suspended/active guilds keep their status on rejoin/sync."""
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                INSERT INTO connected_servers (
                    guild_id, guild_name, guild_icon_hash,
                    owner_discord_id, approximate_member_count,
                    server_status, registered_at, last_seen_at)
                VALUES ($1,$2,$3,$4,$5,'PENDING_SETUP',NOW(),NOW())
                ON CONFLICT (guild_id) DO UPDATE SET
                    guild_name = EXCLUDED.guild_name,
                    guild_icon_hash = EXCLUDED.guild_icon_hash,
                    owner_discord_id = EXCLUDED.owner_discord_id,
                    approximate_member_count =
                        EXCLUDED.approximate_member_count,
                    server_status = CASE
                        WHEN connected_servers.server_status
                            IN ('SUSPENDED','LIMITED','ACTIVE',
                                'PENDING_SETUP')
                        THEN connected_servers.server_status
                        ELSE 'PENDING_SETUP' END,
                    last_seen_at = NOW(),
                    disconnected_at = NULL,
                    updated_at = NOW()
                RETURNING *
                """,
                str(guild_id), guild_name[:160], icon_hash,
                str(owner_discord_id) if owner_discord_id else None,
                member_count)
            await connection.execute(
                "INSERT INTO server_access_control (guild_id) "
                "VALUES ($1) ON CONFLICT (guild_id) DO NOTHING",
                str(guild_id))
            await connection.execute(
                """
                INSERT INTO guild_settings
                    (guild_id, guild_name, owner_discord_id)
                VALUES ($1,$2,$3)
                ON CONFLICT (guild_id) DO UPDATE SET
                    guild_name = EXCLUDED.guild_name,
                    owner_discord_id = EXCLUDED.owner_discord_id,
                    updated_at = NOW()
                """,
                str(guild_id), guild_name[:160],
                str(owner_discord_id) if owner_discord_id else None)
            await connection.execute(
                "INSERT INTO server_install_events "
                "(guild_id, event_type, event_details) "
                "VALUES ($1,$2,$3::jsonb)",
                str(guild_id), event_type,
                json.dumps({"guild_name": guild_name}))
    return dict(row)


async def disconnect_guild(pool, *, guild_id: int,
                           guild_name: str = "") -> None:
    """Mark disconnected; historical records are preserved."""
    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.execute(
                "UPDATE connected_servers SET "
                "server_status='DISCONNECTED', disconnected_at=NOW(), "
                "last_seen_at=NOW(), updated_at=NOW() "
                "WHERE guild_id=$1", str(guild_id))
            await connection.execute(
                "INSERT INTO server_install_events "
                "(guild_id, event_type, event_details) "
                "VALUES ($1,'BOT_REMOVED',$2::jsonb)",
                str(guild_id), json.dumps({"guild_name": guild_name}))


async def get_server(pool, guild_id: int) -> Optional[Dict[str, Any]]:
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            SELECT s.*, a.is_suspended, a.suspended_reason,
                   g.display_name, g.description, g.logo_url,
                   g.language, g.timezone, g.currency_display,
                   g.setup_completed_at
            FROM connected_servers s
            LEFT JOIN server_access_control a
                ON a.guild_id = s.guild_id
            LEFT JOIN guild_settings g ON g.guild_id = s.guild_id
            WHERE s.guild_id = $1
            """, str(guild_id))
    return dict(row) if row else None


async def list_servers(pool, limit: int = 25) -> List[Dict[str, Any]]:
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            "SELECT guild_id, guild_name, server_status, "
            "approximate_member_count, registered_at, last_seen_at "
            "FROM connected_servers ORDER BY registered_at DESC "
            "LIMIT $1", limit)
    return [dict(r) for r in rows]


async def update_settings(pool, *, guild_id: int,
                          display_name: Optional[str] = None,
                          description: Optional[str] = None,
                          logo_url: Optional[str] = None,
                          language: Optional[str] = None,
                          timezone: Optional[str] = None,
                          currency_display: Optional[str] = None
                          ) -> Dict[str, Any]:
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            INSERT INTO guild_settings (guild_id, display_name,
                description, logo_url, language, timezone,
                currency_display)
            VALUES ($1,$2,$3,$4,COALESCE($5,'en'),
                    COALESCE($6,'Asia/Kolkata'),
                    COALESCE($7,'KAT Coins'))
            ON CONFLICT (guild_id) DO UPDATE SET
                display_name = COALESCE(EXCLUDED.display_name,
                                        guild_settings.display_name),
                description = COALESCE(EXCLUDED.description,
                                       guild_settings.description),
                logo_url = COALESCE(EXCLUDED.logo_url,
                                    guild_settings.logo_url),
                language = COALESCE($5, guild_settings.language),
                timezone = COALESCE($6, guild_settings.timezone),
                currency_display = COALESCE(
                    $7, guild_settings.currency_display),
                updated_at = NOW()
            RETURNING *
            """,
            str(guild_id), display_name, description, logo_url,
            language, timezone, currency_display)
    return dict(row)


async def set_channel_binding(pool, *, guild_id: int, channel_key: str,
                              channel_id: int, actor_discord_id: int
                              ) -> None:
    if channel_key not in CHANNEL_KEYS:
        raise ValueError("Unknown channel key.")
    async with pool.acquire() as connection:
        await connection.execute(
            """
            INSERT INTO server_channel_bindings (
                guild_id, channel_key, discord_channel_id,
                channel_type, is_required, configured_by_discord_id)
            VALUES ($1,$2,$3,'TEXT',FALSE,$4)
            ON CONFLICT (guild_id, channel_key) DO UPDATE SET
                discord_channel_id = EXCLUDED.discord_channel_id,
                configured_by_discord_id =
                    EXCLUDED.configured_by_discord_id,
                updated_at = NOW()
            """,
            str(guild_id), channel_key, str(channel_id),
            str(actor_discord_id))


async def list_channel_bindings(pool, guild_id: int) -> Dict[str, str]:
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            "SELECT channel_key, discord_channel_id "
            "FROM server_channel_bindings WHERE guild_id=$1",
            str(guild_id))
    return {r["channel_key"]: r["discord_channel_id"] for r in rows}


async def is_feature_enabled(pool, guild_id: int, feature: str) -> bool:
    if feature not in FEATURES:
        return False
    async with pool.acquire() as connection:
        value = await connection.fetchval(
            "SELECT is_enabled FROM server_feature_toggles "
            "WHERE guild_id=$1 AND feature_key=$2",
            str(guild_id), feature)
    if value is None:
        return FEATURE_DEFAULTS[feature]
    return bool(value)


async def set_feature(pool, *, guild_id: int, feature: str,
                      enabled: bool, actor_discord_id: int) -> None:
    if feature not in FEATURES:
        raise ValueError("Unknown feature.")
    async with pool.acquire() as connection:
        await connection.execute(
            """
            INSERT INTO server_feature_toggles (
                guild_id, feature_key, is_enabled,
                updated_by_discord_id)
            VALUES ($1,$2,$3,$4)
            ON CONFLICT (guild_id, feature_key) DO UPDATE SET
                is_enabled = EXCLUDED.is_enabled,
                updated_by_discord_id = EXCLUDED.updated_by_discord_id,
                updated_at = NOW()
            """,
            str(guild_id), feature, enabled, str(actor_discord_id))


async def list_features(pool, guild_id: int) -> Dict[str, bool]:
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            "SELECT feature_key, is_enabled "
            "FROM server_feature_toggles WHERE guild_id=$1",
            str(guild_id))
    result = dict(FEATURE_DEFAULTS)
    for row in rows:
        if row["feature_key"] in result:
            result[row["feature_key"]] = bool(row["is_enabled"])
    return result


async def complete_setup(pool, *, guild_id: int) -> None:
    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.execute(
                "UPDATE guild_settings SET setup_completed_at=NOW(), "
                "updated_at=NOW() WHERE guild_id=$1", str(guild_id))
            await connection.execute(
                "UPDATE connected_servers SET "
                "server_status='ACTIVE', updated_at=NOW() "
                "WHERE guild_id=$1 AND server_status <> 'SUSPENDED'",
                str(guild_id))


async def reset_configuration(pool, *, guild_id: int) -> None:
    """Clear config only; listings/tickets/records are preserved."""
    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.execute(
                "DELETE FROM server_channel_bindings "
                "WHERE guild_id=$1", str(guild_id))
            await connection.execute(
                "DELETE FROM server_feature_toggles "
                "WHERE guild_id=$1", str(guild_id))
            await connection.execute(
                "UPDATE guild_settings SET display_name=NULL, "
                "description=NULL, logo_url=NULL, "
                "setup_completed_at=NULL, updated_at=NOW() "
                "WHERE guild_id=$1", str(guild_id))
            await connection.execute(
                "UPDATE connected_servers SET "
                "server_status='PENDING_SETUP', updated_at=NOW() "
                "WHERE guild_id=$1 AND server_status='ACTIVE'",
                str(guild_id))


async def suspend_server(pool, *, guild_id: int, actor_discord_id: int,
                         reason: str) -> None:
    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.execute(
                "INSERT INTO server_access_control (guild_id, "
                "is_suspended, suspended_reason, "
                "suspended_by_discord_id, suspended_at) "
                "VALUES ($1,TRUE,$2,$3,NOW()) "
                "ON CONFLICT (guild_id) DO UPDATE SET "
                "is_suspended=TRUE, suspended_reason=$2, "
                "suspended_by_discord_id=$3, suspended_at=NOW(), "
                "updated_at=NOW()",
                str(guild_id), reason, str(actor_discord_id))
            await connection.execute(
                "UPDATE connected_servers SET "
                "server_status='SUSPENDED', updated_at=NOW() "
                "WHERE guild_id=$1", str(guild_id))


async def reactivate_server(pool, *, guild_id: int) -> None:
    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.execute(
                "UPDATE server_access_control SET is_suspended=FALSE, "
                "suspended_reason=NULL, updated_at=NOW() "
                "WHERE guild_id=$1", str(guild_id))
            await connection.execute(
                "UPDATE connected_servers SET server_status="
                "CASE WHEN EXISTS (SELECT 1 FROM guild_settings g "
                "WHERE g.guild_id=$1 AND "
                "g.setup_completed_at IS NOT NULL) "
                "THEN 'ACTIVE' ELSE 'PENDING_SETUP' END, "
                "updated_at=NOW() WHERE guild_id=$1", str(guild_id))


async def is_suspended(pool, guild_id: int) -> bool:
    async with pool.acquire() as connection:
        value = await connection.fetchval(
            "SELECT is_suspended FROM server_access_control "
            "WHERE guild_id=$1", str(guild_id))
    return bool(value)


async def set_maintenance(pool, *, enabled: bool,
                          actor_discord_id: int) -> None:
    async with pool.acquire() as connection:
        await connection.execute(
            "INSERT INTO kat_global_settings (setting_key, "
            "setting_value, updated_by_discord_id) "
            "VALUES ('maintenance_mode', $1::jsonb, $2) "
            "ON CONFLICT (setting_key) DO UPDATE SET "
            "setting_value=$1::jsonb, updated_by_discord_id=$2, "
            "updated_at=NOW()",
            json.dumps({"enabled": enabled}), str(actor_discord_id))


async def maintenance_enabled(pool) -> bool:
    async with pool.acquire() as connection:
        value = await connection.fetchval(
            "SELECT setting_value FROM kat_global_settings "
            "WHERE setting_key='maintenance_mode'")
    if value is None:
        return False
    if isinstance(value, str):
        value = json.loads(value)
    return bool(value.get("enabled"))
