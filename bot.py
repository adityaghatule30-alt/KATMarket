
import asyncio
import logging

import discord
from discord.ext import commands

from kat_market.core.config import Config
from kat_market.core.command_tree import KATCommandTree

from kat_market.database.connection import (
    initialize_database,
    close_database,
)

from kat_market.services.servers import (
    sync_connected_servers,
    register_connected_server,
    mark_server_disconnected,
)


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("kat_market")


class KATMarket(commands.Bot):

    def __init__(self):
        intents = discord.Intents.default()
        # Message Content is privileged: enable only when AI
        # mention/reply mode is configured (KAT_AI_MENTION_MODE=1)
        # AND enabled in the Discord Developer Portal. /ask works
        # without it.
        import os as _os
        if _os.getenv("KAT_AI_MENTION_MODE") == "1":
            intents.message_content = True

        super().__init__(
            command_prefix="!",
            intents=intents,
            help_command=None,
            tree_cls=KATCommandTree,
        )

        self.server_sync_complete = False

    async def setup_hook(self):
        # Connect Neon first.
        await initialize_database()

        extensions = [
            "kat_market.cogs.general",
            "kat_market.cogs.marketplace",
            "kat_market.cogs.marketplace_categories",
            "kat_market.cogs.catalogue",
            "kat_market.cogs.security",
            "kat_market.cogs.middleman",
            "kat_market.cogs.economy_events",
            "kat_market.cogs.partner_staff",
            "kat_market.cogs.ai_support",
            "kat_market.cogs.ops_whatsapp",
            "kat_market.cogs.community",
            # Staff approval buttons/commands. Loaded after the
            # marketplace cog; re-registers pending review views
            # from Neon in cog_load.
            "kat_market.cogs.vehicle_review",
        ]

        for extension in extensions:
            await self.load_extension(extension)
            print(f"[KAT] Loaded: {extension}")

        # Synchronise Discord slash commands.
        guild_id = Config.get_guild_id()

        if guild_id:
            guild = discord.Object(id=guild_id)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            print("[KAT] Guild commands synchronized.")
        else:
            await self.tree.sync()
            print("[KAT] Global commands synchronized.")

    async def on_ready(self):
        print(f"KAT Market online: {self.user}")

        await self.change_presence(
            activity=discord.Game(
                name="Grand Mobile RP Server 2"
            )
        )

        # Run initial server sync after Discord is ready.
        if not self.server_sync_complete:
            try:
                await sync_connected_servers(self.guilds)
                self.server_sync_complete = True
                print("[KAT] Connected servers synchronized.")

            except Exception:
                logger.exception(
                    "[KAT] Initial server synchronization failed."
                )

    async def on_guild_join(self, guild: discord.Guild):
        try:
            await register_connected_server(
                guild,
                event_type="BOT_ADDED",
            )

            print(
                f"[KAT] Joined server: {guild.name} ({guild.id})"
            )

        except Exception:
            logger.exception(
                "[KAT] Could not register joined server."
            )

    async def on_guild_remove(self, guild: discord.Guild):
        try:
            await mark_server_disconnected(guild)

            print(
                f"[KAT] Left server: {guild.name} ({guild.id})"
            )

        except Exception:
            logger.exception(
                "[KAT] Could not update disconnected server."
            )

    async def close(self):
        try:
            await close_database()
        finally:
            await super().close()


async def main():
    Config.validate()

    bot = KATMarket()

    async with bot:
        await bot.start(Config.DISCORD_TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
