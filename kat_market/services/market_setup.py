"""Automatic marketplace setup + channel routing (V73).

Creates/reuses category + channels, forum where supported,
registers per-guild mappings in server_channel_bindings and
partner configuration. Never deletes unrelated channels.
"""
import discord

from kat_market.services import partner_setup

CATEGORY_NAME = "『 🐈 』 KAT MARKET"
# mapping key -> (channel name, kind)
CHANNELS = {
    "MARKETPLACE": ("marketplace", "text"),
    "CARS": ("🚗・cars", "forum"),
    "SKINS": ("👕・skins", "forum"),
    "HOUSES": ("🏠・houses", "forum"),
    "BUSINESSES": ("🏢・businesses", "forum"),
    "OTHER": ("📦・other", "forum"),
    "BUY_REQUESTS": ("🔎・buy-requests", "forum"),
    "COMPLETED_DEALS": ("✅・completed-deals", "text"),
    "ANNOUNCEMENTS": ("📢・announcements", "text"),
    "NOTIFICATIONS": ("🔔・notifications", "text"),
    "INFORMATION": ("📖・information", "text"),
    "SUPPORT": ("🎫・support", "text"),
    "LOGS": ("🔒・logs", "private"),
}
# Existing listing service keys, bound to same channels.
LEGACY_KEYS = {
    "CARS": "VEHICLE_LISTINGS",
    "SKINS": "SKIN_LISTINGS",
    "HOUSES": "PROPERTY_LISTINGS",
    "BUSINESSES": "BUSINESS_LISTINGS",
    "OTHER": "OTHER_LISTINGS",
    "ANNOUNCEMENTS": "PARTNER_ANNOUNCEMENTS",
    "NOTIFICATIONS": "GENERAL_NOTIFICATIONS",
    "SUPPORT": "SUPPORT_TICKETS",
}
READ_ONLY = {"ANNOUNCEMENTS", "NOTIFICATIONS", "INFORMATION",
             "COMPLETED_DEALS"}


def _find(guild, name):
    bare = name.split("・")[-1]
    aliases = {name, bare, "kat-" + bare}
    for channel in guild.channels:
        if channel.name in aliases or \
                channel.name.endswith("・" + bare):
            return channel
    return None


async def run_setup(pool, *, guild, actor_id):
    me = guild.me
    if me is None or not me.guild_permissions.manage_channels:
        raise PermissionError(
            "KAT needs Manage Channels permission. Server "
            "Settings → Roles → KAT bot role → enable it.")
    created, reused, failures = [], [], []
    category = None
    for cat in guild.categories:
        if "KAT MARKET" in cat.name.upper():
            category = cat
            break
    category_created = False
    if category is None:
        category = await guild.create_category(
            CATEGORY_NAME, reason="KAT Market setup")
        category_created = True
        created.append(CATEGORY_NAME)
    else:
        reused.append(CATEGORY_NAME)

    channels = {}
    for key, (name, kind) in CHANNELS.items():
        existing = _find(guild, name)
        if existing is not None:
            reused.append(f"#{existing.name}")
            channels[key] = str(existing.id)
            continue
        try:
            overwrites = {}
            if key in READ_ONLY:
                overwrites[guild.default_role] = \
                    discord.PermissionOverwrite(
                        send_messages=False)
            if kind == "private":
                overwrites[guild.default_role] = \
                    discord.PermissionOverwrite(
                        view_channel=False)
                try:
                    overwrites[me] = \
                        discord.PermissionOverwrite(
                            view_channel=True,
                            send_messages=True)
                except TypeError:
                    pass
            if kind == "forum" and hasattr(
                    guild, "create_forum"):
                try:
                    channel = await guild.create_forum(
                        name, category=category,
                        overwrites=overwrites,
                        reason="KAT Market setup")
                except Exception:
                    channel = await guild.create_text_channel(
                        name, category=category,
                        overwrites=overwrites,
                        reason="KAT Market setup")
            else:
                channel = await guild.create_text_channel(
                    name, category=category,
                    overwrites=overwrites,
                    reason="KAT Market setup")
            created.append(f"#{name}")
            channels[key] = str(channel.id)
        except Exception as exc:
            failures.append(f"{name}: {type(exc).__name__}")

    # Register mappings (per-guild, isolated).
    mapped = 0
    try:
        async with pool.acquire() as conn:
            for key, channel_id in channels.items():
                for binding_key in {key, LEGACY_KEYS.get(key)}:
                    if not binding_key:
                        continue
                    await conn.execute(
                        "INSERT INTO server_channel_bindings "
                        "(guild_id, channel_key, "
                        "discord_channel_id, channel_type, "
                        "is_required, configured_by_discord_id) "
                        "VALUES ($1,$2,$3,'TEXT',FALSE,$4) "
                        "ON CONFLICT (guild_id, channel_key) "
                        "DO UPDATE SET discord_channel_id="
                        "EXCLUDED.discord_channel_id, "
                        "configured_by_discord_id="
                        "EXCLUDED.configured_by_discord_id, "
                        "updated_at=NOW()",
                        str(guild.id), binding_key,
                        str(channel_id), str(actor_id))
                mapped += 1
    except Exception as exc:
        failures.append(f"mappings: {type(exc).__name__}")

    # Legacy hubs preserved + mapped, never deleted.
    for legacy_key, legacy_name in (
            ("VEHICLE_MARKET", "vehicle-market"),
            ("PROPERTY_MARKET", "property-market"),
            ("ITEM_MARKET", "item-market")):
        found = _find(guild, legacy_name)
        if found is not None:
            channels[legacy_key] = str(found.id)
            reused.append(f"#{found.name} (legacy hub)")
    # Verify readback matches real IDs.
    verified = 0
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT channel_key, discord_channel_id FROM "
                "server_channel_bindings WHERE guild_id=$1",
                str(guild.id))
        saved = {r["channel_key"]: str(
            r["discord_channel_id"]) for r in rows}
        verified = sum(
            1 for k, v in channels.items()
            if saved.get(k) == str(v))
    except Exception:
        pass
    config = await partner_setup.get_config(
        pool, guild_id=guild.id) or {}
    merged = dict(partner_setup._as_dict(
        config.get("channels")))
    merged.update({k.lower(): v for k, v in channels.items()})
    merged["category"] = str(category.id)
    try:
        await partner_setup.save_setup(
            pool, guild_id=guild.id, actor_id=actor_id,
            channels=merged)
    except ValueError:
        failures.append(
            "partner config not saved (main server / "
            "not activated); channel mappings still saved")
    return {
        "created": created, "reused": reused,
        "failures": failures,
        "category_created": category_created,
        "channels": channels, "mapped": mapped,
        "verified": verified,
    }
