"""Central Admin Server + channel configuration (V20)."""

import json
from typing import Dict, Optional

from kat_market.services import multi_server

MARKETPLACE_CHANNELS = {
    "CARS": "VEHICLE_LISTINGS", "SKINS": "SKIN_LISTINGS",
    "HOUSES": "PROPERTY_LISTINGS", "APARTMENTS": "PROPERTY_LISTINGS",
    "BUSINESSES": "BUSINESS_LISTINGS", "OTHER": "OTHER_LISTINGS",
}
COMMUNITY_CHANNELS = {
    "SUPPORT": "SUPPORT_TICKETS", "EVENTS": "EVENTS",
    "ADVERTISEMENTS": "ADVERTISEMENT_PUBLICATION",
    "DONATIONS": "DONATION_ANNOUNCEMENTS",
    "SECURITY": "SECURITY_REPORTS",
    "PARTNER": "PARTNER_ANNOUNCEMENTS",
    "NOTIFICATIONS": "GENERAL_NOTIFICATIONS",
}
REVIEW_CHANNELS = {
    "MAIN": "REVIEW_MAIN", "CARS": "REVIEW_CARS",
    "SKINS": "REVIEW_SKINS", "PROPERTIES": "REVIEW_PROPERTIES",
    "BUSINESSES": "REVIEW_BUSINESSES", "OTHER": "REVIEW_OTHER",
    "SECURITY": "REVIEW_SECURITY",
    "ESCALATION": "REVIEW_ESCALATION",
    "ADMIN_NOTIFICATIONS": "ADMIN_NOTIFICATIONS",
}
ALL_CHANNEL_KEYS = tuple(
    set(MARKETPLACE_CHANNELS.values())
    | set(COMMUNITY_CHANNELS.values())
    | set(REVIEW_CHANNELS.values())
    | {"MARKETPLACE_LISTINGS", "VEHICLE_REVIEW",
       "CARS", "SKINS", "HOUSES", "BUSINESSES",
       "OTHER", "BUY_REQUESTS", "COMPLETED_DEALS",
       "ANNOUNCEMENTS", "NOTIFICATIONS",
       "INFORMATION", "SUPPORT", "LOGS"})


async def _audit(conn, guild_id, actor, action, details):
    await conn.execute(
        "INSERT INTO config_audit_logs (guild_id, "
        "actor_discord_id, action, details) VALUES ($1,$2,$3,$4)",
        str(guild_id) if guild_id else None, str(actor), action,
        json.dumps(details))


async def set_admin_guild(pool, *, guild_id: int,
                          actor_discord_id: int):
    """Only one active central Admin Server (global setting)."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "INSERT INTO kat_global_settings (setting_key, "
                "setting_value, updated_by_discord_id) VALUES "
                "('central_admin_guild', $1::jsonb, $2) "
                "ON CONFLICT (setting_key) DO UPDATE SET "
                "setting_value=$1::jsonb, "
                "updated_by_discord_id=$2, updated_at=NOW()",
                json.dumps({"guild_id": str(guild_id)}),
                str(actor_discord_id))
            await _audit(conn, guild_id, actor_discord_id,
                         "SET_CENTRAL_ADMIN",
                         {"guild_id": str(guild_id)})


async def get_admin_guild(pool) -> Optional[int]:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT setting_value FROM kat_global_settings "
            "WHERE setting_key='central_admin_guild'")
    if not row:
        return None
    value = row["setting_value"]
    if isinstance(value, str):
        value = json.loads(value)
    return int(value["guild_id"])


async def set_binding(pool, *, guild_id: int, channel_key: str,
                      channel_id: int, actor_discord_id: int):
    if channel_key not in ALL_CHANNEL_KEYS:
        raise ValueError("Unknown channel key.")
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                INSERT INTO server_channel_bindings (guild_id,
                    channel_key, discord_channel_id, channel_type,
                    is_required, configured_by_discord_id)
                VALUES ($1,$2,$3,'TEXT',FALSE,$4)
                ON CONFLICT (guild_id, channel_key) DO UPDATE SET
                    discord_channel_id=EXCLUDED.discord_channel_id,
                    configured_by_discord_id=
                        EXCLUDED.configured_by_discord_id,
                    updated_at=NOW()
                """, str(guild_id), channel_key, str(channel_id),
                str(actor_discord_id))
            await _audit(conn, guild_id, actor_discord_id,
                         "SET_CHANNEL",
                         {"key": channel_key,
                          "channel_id": str(channel_id)})


async def clear_binding(pool, *, guild_id: int, channel_key: str,
                        actor_discord_id: int):
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "DELETE FROM server_channel_bindings WHERE "
                "guild_id=$1 AND channel_key=$2",
                str(guild_id), channel_key)
            await _audit(conn, guild_id, actor_discord_id,
                         "CLEAR_CHANNEL", {"key": channel_key})


async def bindings(pool, guild_id: int) -> Dict[str, str]:
    return await multi_server.list_channel_bindings(pool, guild_id)


async def resolve_review_channel(pool, *, category: str
                                 ) -> Optional[Dict]:
    """Central review destination for a category; falls back to
    main review channel, then legacy VEHICLE_REVIEW binding."""
    admin_guild = await get_admin_guild(pool)
    if not admin_guild:
        return None
    admin_bindings = await bindings(pool, admin_guild)
    key = REVIEW_CHANNELS.get(category.upper(), "REVIEW_MAIN")
    channel = (admin_bindings.get(key)
               or admin_bindings.get("REVIEW_MAIN")
               or admin_bindings.get("VEHICLE_REVIEW"))
    if not channel:
        return {"admin_guild_id": admin_guild, "channel_id": None}
    return {"admin_guild_id": admin_guild,
            "channel_id": int(channel)}


async def config_status(pool, *, guild_id: int) -> Dict:
    local = await bindings(pool, guild_id)
    admin_guild = await get_admin_guild(pool)
    status = {}
    for label, key in {**MARKETPLACE_CHANNELS,
                       **COMMUNITY_CHANNELS}.items():
        status[label] = ("CONFIGURED" if local.get(key)
                         else "MISSING")
    return {
        "guild_id": guild_id, "channels": status,
        "bindings": local,
        "central_admin_guild": admin_guild,
        "is_central_admin": admin_guild == guild_id,
        "review_routing": bool(admin_guild),
    }


RECOMMENDED_CHANNELS = (
    ("kat-market", "MARKETPLACE_LISTINGS"),
    ("kat-support", "SUPPORT_TICKETS"),
    ("kat-events", "EVENTS"),
    ("kat-announcements", "GENERAL_NOTIFICATIONS"),
)


def recommended_plan(existing_names):
    """Channels to create; never duplicate similar names."""
    existing = {n.lower() for n in existing_names}
    return [(name, key) for name, key in RECOMMENDED_CHANNELS
            if name not in existing]
