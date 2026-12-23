"""Central authorization (V60).

Hierarchy: Bot Owner > Main Admins > Partner Owner >
Partner Admins > Middlemen > Players. Partner permissions
never cross guilds. IDs normalized as strings, env-only.
"""
import logging
import os

from kat_market.services.access_control import (
    global_creator_ids, is_global_creator, is_main_guild,
    main_guild_id, normalize_discord_id)

logger = logging.getLogger("kat_market.permissions")


def is_bot_owner(user_id) -> bool:
    owner = normalize_discord_id(
        os.getenv("KAT_BOT_OWNER_ID", ""))
    if owner:
        return normalize_discord_id(user_id) == owner
    return is_global_creator(user_id)


def is_main_server(guild_id) -> bool:
    return is_main_guild(guild_id)


def _member_flags(interaction):
    user = interaction.user
    guild = interaction.guild
    perms = getattr(user, "guild_permissions", None)
    return {
        "guild_owner": bool(
            guild and user.id == guild.owner_id),
        "administrator": bool(
            perms and perms.administrator),
        "manage_guild": bool(perms and perms.manage_guild),
        "kat_admin_role": _has_kat_admin_role(interaction),
    }


def _has_kat_admin_role(interaction) -> bool:
    role_id = normalize_discord_id(
        os.getenv("KAT_ADMIN_ROLE_ID", ""))
    roles = getattr(interaction.user, "roles", []) or []
    if role_id:
        return any(str(r.id) == role_id for r in roles)
    return any(r.name == "KAT Market Admin" for r in roles)


def is_main_admin(user_id, guild_id, interaction=None) -> bool:
    if is_bot_owner(user_id):
        return True
    if not is_main_server(guild_id):
        return False
    if interaction is None:
        return False
    flags = _member_flags(interaction)
    return (flags["guild_owner"] or flags["administrator"]
            or flags["kat_admin_role"])


def is_partner_owner(user_id, guild_id,
                     interaction=None) -> bool:
    if is_main_server(guild_id):
        return False
    if interaction is not None and interaction.guild:
        return interaction.user.id == \
            interaction.guild.owner_id
    return False


def has_partner_admin_permission(user_id, guild_id,
                                 interaction=None) -> bool:
    if is_bot_owner(user_id):
        return True
    if interaction is None or interaction.guild is None:
        return False
    if normalize_discord_id(
            interaction.guild.id) != \
            normalize_discord_id(guild_id):
        return False  # no cross-server grants
    flags = _member_flags(interaction)
    return (flags["guild_owner"] or flags["administrator"]
            or flags["manage_guild"])


def check_admin(interaction, command: str) -> bool:
    """Shared /set-style admin check with diagnostics."""
    user_id = interaction.user.id
    guild_id = interaction.guild_id
    owner = is_bot_owner(user_id)
    main = is_main_server(guild_id)
    if owner:
        allowed, reason = True, "bot_owner"
    elif main:
        allowed = is_main_admin(user_id, guild_id,
                                interaction)
        reason = "main_admin" if allowed else "not_main_admin"
    else:
        allowed = has_partner_admin_permission(
            user_id, guild_id, interaction)
        reason = "partner_admin" if allowed else \
            "not_partner_admin"
    logger.info(
        "[KAT] auth %s user=%s guild=%s bot_owner=%s "
        "main_server=%s allowed=%s reason=%s",
        command, user_id, guild_id, owner, main, allowed,
        reason)
    return allowed
