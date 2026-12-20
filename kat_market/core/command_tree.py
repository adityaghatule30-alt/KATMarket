
import asyncio
import logging

import discord
from discord import app_commands

from kat_market.services.profiles import ensure_member_profile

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
