"""Automatic marketplace section setup (V66).

Creates/reuses category + channels, forum where supported,
saves IDs into partner configuration. Never deletes.
"""
import discord

from kat_market.services import partner_setup

CATEGORY_NAME = "『 🐈 』 KAT MARKET"
# key -> (name, kind) kind: text | forum
CHANNELS = {
    "announcements": ("kat-announcements", "text"),
    "marketplace": ("marketplace", "forum"),
    "vehicle_market": ("vehicle-market", "forum"),
    "property_market": ("property-market", "forum"),
    "item_market": ("item-market", "forum"),
    "buy_requests": ("buy-requests", "forum"),
    "notifications": ("kat-notifications", "text"),
    "support": ("kat-support", "text"),
}
READ_ONLY = {"announcements", "notifications"}


def _find(guild, name):
    for channel in guild.channels:
        if channel.name == name or \
                channel.name.endswith("・" + name):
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

    config = await partner_setup.get_config(
        pool, guild_id=guild.id) or {}
    merged = dict(partner_setup._as_dict(
        config.get("channels")))
    merged.update(channels)
    merged["category"] = str(category.id)
    try:
        await partner_setup.save_setup(
            pool, guild_id=guild.id, actor_id=actor_id,
            channels=merged)
    except ValueError:
        failures.append(
            "channel IDs not saved to partner config "
            "(main server / not activated)")
    return {
        "created": created, "reused": reused,
        "failures": failures,
        "category_created": category_created,
        "channels": channels,
    }
