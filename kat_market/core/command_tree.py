
import asyncio
import logging
import time

import discord
from discord import app_commands

from kat_market.services.profiles import ensure_member_profile
from kat_market.database.connection import get_pool
from kat_market.services import multi_server as _ms
from kat_market.utils.interactions import (
    handle_interaction_error, safe_error)

logger = logging.getLogger("kat_market.profiles")

# V25: the multi-server guard runs BEFORE the command callback, i.e.
# before any acknowledgement, so its database queries count against
# Discord's ~3s interaction deadline. Three sequential Neon queries
# here were a systemic cause of 10062 "Unknown interaction" errors.
# Guard results are now fetched in parallel, cached briefly, and
# time-boxed (fail-open, as before, on error/timeout).
_GUARD_CACHE_TTL = 10.0
_GUARD_TIMEOUT = 2.0
_guard_cache = {}


def clear_guard_cache():
    _guard_cache.clear()


async def _cached(key, factory):
    now = time.monotonic()
    hit = _guard_cache.get(key)
    if hit is not None and hit[0] > now:
        return hit[1]
    value = await factory()
    _guard_cache[key] = (now + _GUARD_CACHE_TTL, value)
    return value


class KATCommandTree(app_commands.CommandTree):

    async def on_error(self, interaction, error):
        command = getattr(interaction, "command", None)
        name = getattr(command, "qualified_name", None) or \
            getattr(command, "name", None)
        await handle_interaction_error(
            interaction, error, name=name)

    async def interaction_check(
        self,
        interaction: discord.Interaction
    ) -> bool:

        if interaction.user.bot:
            return True

        # Create/update profile without delaying Discord's response.
        asyncio.create_task(
            self._register_member(interaction)
        )

        # Multi-server guards: maintenance, suspension, feature
        # toggles. Setup/server/kat commands always pass so admins
        # and the global owner can recover configuration.
        try:
            command = interaction.command
            top = command.name if command else ""
            parent = getattr(command, "parent", None)
            while parent is not None:
                top = parent.name
                parent = getattr(parent, "parent", None)
            if top in ("setup", "server", "kat", "ping"):
                return True
            pool = get_pool()
            feature = _ms.COMMAND_FEATURES.get(top)
            guild_id = interaction.guild_id

            async def _maintenance():
                return await _cached(
                    "maintenance",
                    lambda: _ms.maintenance_enabled(pool))

            async def _suspended():
                if not guild_id:
                    return False
                return await _cached(
                    f"suspended:{guild_id}",
                    lambda: _ms.is_suspended(pool, guild_id))

            async def _feature():
                if not guild_id or not feature:
                    return True
                return await _cached(
                    f"feature:{guild_id}:{feature}",
                    lambda: _ms.is_feature_enabled(
                        pool, guild_id, feature))

            maintenance, suspended, feature_enabled = \
                await asyncio.wait_for(
                    asyncio.gather(
                        _maintenance(), _suspended(), _feature()),
                    timeout=_GUARD_TIMEOUT)
            if maintenance:
                if not await _ms.is_global_owner(
                        pool, interaction.user.id):
                    await safe_error(
                        interaction,
                        "KAT Market is under maintenance. "
                        "Please try again later.")
                    return False
                return True
            if suspended:
                await safe_error(
                    interaction,
                    "KAT Market is suspended in this server. "
                    "Contact the KAT team.")
                return False
            if not feature_enabled:
                await safe_error(
                    interaction,
                    "This feature is disabled in this server.")
                return False
        except Exception:
            logger.exception(
                "[KAT] Multi-server guard check failed; allowing.")
        return True

    async def _register_member(
        self,
        interaction: discord.Interaction
    ):
        try:
            await ensure_member_profile(
                interaction.user,
                interaction.guild_id
            )

        except Exception:
            logger.exception(
                "[KAT] Automatic member profile registration failed."
            )
