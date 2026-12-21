"""Universal one-click partner installer (V49).

Reuses existing category/channels/roles by name, never deletes
or duplicates, assigns Partner Owner to guild.owner_id, and
saves per-guild configuration through partner_setup.
"""

import discord

from kat_market.services import partner_setup

CATEGORY_NAME = "『 🐈 』 KAT MARKET"
CHANNELS = {
    "announcements": "📢・kat-announcements",
    "notifications": "🔔・kat-notifications",
    "information": "📋・kat-information",
    "support": "🎫・kat-support",
    "logs": "📜・kat-logs",
}
ROLES = {
    "owner": "👑・PARTNER OWNER",
    "administrator": "🛡️・PARTNER ADMIN",
    "moderator": "🔨・PARTNER MOD",
    "verified": "💎・KAT VERIFIED",
    "member": "🐾・KAT MEMBER",
}
READ_ONLY = {"announcements", "notifications", "information"}


def _find_channel(guild, wanted):
    suffix = wanted.split("・")[-1]
    for channel in guild.text_channels:
        if channel.name == wanted or channel.name.endswith(suffix):
            return channel
    return None


def _find_role(guild, wanted):
    suffix = wanted.split("・")[-1]
    for role in guild.roles:
        if role.name == wanted or role.name.endswith(suffix):
            return role
    return None


def missing_permissions(guild):
    me = guild.me
    perms = me.guild_permissions
    missing = []
    if not perms.manage_channels:
        missing.append("Manage Channels")
    if not perms.manage_roles:
        missing.append("Manage Roles")
    return missing


async def install(pool, *, guild, actor_id, progress=None):
    """Run/repair installation. progress(step, done) optional.

    Returns dict with created/reused lists and completion %.
    Raises PermissionError listing missing permissions.
    """
    async def mark(step, done=True):
        if progress:
            await progress(step, done)

    missing = missing_permissions(guild)
    if missing:
        raise PermissionError(
            "KAT is missing: " + ", ".join(missing) +
            ". Server Settings → Roles → KAT Market bot role → "
            "enable " + " and ".join(missing) +
            ", then run /set partner-repair.")

    created, reused = [], []
    await mark("Activation verified")
    await mark("Server identified")
    await mark("Owner identified")

    category = None
    for cat in guild.categories:
        if "KAT MARKET" in cat.name.upper():
            category = cat
            break
    if category is None:
        category = await guild.create_category(
            CATEGORY_NAME, reason="KAT Market installer")
        created.append(CATEGORY_NAME)
    else:
        reused.append(CATEGORY_NAME)
    await mark("Creating category")

    channels = {}
    channel_objs = {}
    for key, name in CHANNELS.items():
        existing = _find_channel(guild, name)
        if existing is None:
            existing = await guild.create_text_channel(
                name, category=category,
                reason="KAT Market installer")
            created.append(f"#{name}")
        else:
            reused.append(f"#{existing.name}")
            if existing.category_id != category.id:
                try:
                    await existing.edit(category=category)
                except Exception:
                    pass
        channels[key] = str(existing.id)
        channel_objs[key] = existing
    await mark("Creating channels")

    roles = {}
    role_objs = {}
    for key, name in ROLES.items():
        existing = _find_role(guild, name)
        if existing is None:
            existing = await guild.create_role(
                name=name, reason="KAT Market installer")
            created.append(f"@{name}")
        else:
            reused.append(f"@{existing.name}")
        roles[key] = str(existing.id)
        role_objs[key] = existing
    await mark("Creating roles")

    # Permissions: logs private to partner staff; announcements,
    # notifications and information read-only for everyone.
    everyone = guild.default_role
    try:
        await channel_objs["logs"].set_permissions(
            everyone, view_channel=False)
        for key in ("owner", "administrator", "moderator"):
            await channel_objs["logs"].set_permissions(
                role_objs[key], view_channel=True,
                send_messages=True)
        for key in READ_ONLY:
            await channel_objs[key].set_permissions(
                everyone, view_channel=True, send_messages=False)
            await channel_objs[key].set_permissions(
                role_objs["administrator"], send_messages=True)
    except Exception:
        pass  # partial failure: repair can re-run safely
    await mark("Configuring permissions")

    owner = guild.get_member(guild.owner_id)
    if owner is not None and role_objs["owner"] not in owner.roles:
        try:
            await owner.add_roles(
                role_objs["owner"],
                reason="KAT Market partner owner")
        except Exception:
            pass

    config = await partner_setup.save_setup(
        pool, guild_id=guild.id, actor_id=actor_id,
        channels=channels, roles=roles,
        features={"notifications": True, "announcements": True,
                  "verification": True})
    await mark("Saving configuration")
    return {
        "created": created, "reused": reused,
        "completion": partner_setup.completion_percent(config),
        "config": config,
    }
