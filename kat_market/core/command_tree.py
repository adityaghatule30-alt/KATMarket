
import asyncio
import logging

import discord
from discord import app_commands

from kat_market.services.profiles import ensure_member_profile
from kat_market.database.connection import get_pool
from kat_market.services import multi_server as _ms

logger = logging.getLogger("kat_market.profiles")


class KATCommandTree(app_commands.CommandTree):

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
            if await _ms.maintenance_enabled(pool):
                if not await _ms.is_global_owner(
                        pool, interaction.user.id):
                    await interaction.response.send_message(
                        "KAT Market is under maintenance. "
                        "Please try again later.", ephemeral=True)
                    return False
                return True
            if interaction.guild_id:
                if await _ms.is_suspended(
                        pool, interaction.guild_id):
                    await interaction.response.send_message(
                        "KAT Market is suspended in this server. "
                        "Contact the KAT team.", ephemeral=True)
                    return False
                feature = _ms.COMMAND_FEATURES.get(top)
                if feature and not await _ms.is_feature_enabled(
                        pool, interaction.guild_id, feature):
                    await interaction.response.send_message(
                        "This feature is disabled in this server.",
                        ephemeral=True)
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
