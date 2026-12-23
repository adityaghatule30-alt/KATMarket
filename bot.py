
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


def auto_migrate_enabled(env=None) -> bool:
    """True unless KAT_AUTO_MIGRATE is explicitly disabled.

    Default ON preserves the bot-hosting behaviour (pending
    migrations applied on startup). Set KAT_AUTO_MIGRATE=0 on
    hosts where migrations run as an explicit deployment step
    (Render/Railway/VPS) so a restart never migrates production
    by surprise. Accepted off values: 0, false, no, off.
    """
    import os
    value = (env if env is not None else os.environ).get(
        "KAT_AUTO_MIGRATE", "")
    return value.strip().lower() not in ("0", "false", "no", "off")


class KATMarket(commands.Bot):

    def __init__(self):
        intents = discord.Intents.default()
        # Message Content is privileged: enable only when AI
        # mention/reply mode is configured (KAT_AI_MENTION_MODE=1)
        # AND enabled in the Discord Developer Portal. /ask works
        # without it.
        import os as _os
        # Privileged intent: requesting it before it is enabled
        # in the Developer Portal crashes startup
        # (PrivilegedIntentsRequired). Opt in explicitly with
        # KAT_MESSAGE_CONTENT_INTENT=1 after enabling it in the
        # portal; slash commands work without it, while
        # .owner dot commands and AI mention mode need it.
        if (_os.getenv("KAT_MESSAGE_CONTENT_INTENT") == "1"
                or _os.getenv("KAT_AI_MENTION_MODE") == "1"):
            intents.message_content = True
        print("[KAT] V44.2 message_content intent:",
              "ON" if intents.message_content else "OFF")
        from kat_market.services.access_control import (
            global_creator_ids)
        _owners = global_creator_ids()
        print("[KAT] Owner IDs configured:",
              len(_owners),
              [f"…{i[-4:]}" for i in sorted(_owners)]
              or "NONE — set KAT_OWNER_DISCORD_ID")

        super().__init__(
            command_prefix=".",
            intents=intents,
            help_command=None,
            tree_cls=KATCommandTree,
        )

        self.server_sync_complete = False
        # Recorded command-registration state for diagnostics.
        self.command_sync_status = "not_started"
        self.command_sync_count = 0
        self.command_sync_error = None
        self.loaded_extensions = []

    async def setup_hook(self):
        # Apply pending migrations automatically so hosted
        # deployments (bot-hosting) never run against a stale
        # schema. Idempotent; already-applied files are skipped.
        if auto_migrate_enabled():
            try:
                from kat_market.database.migrate import (
                    apply_migrations)
                applied = await apply_migrations()
                print(f"[KAT] Migrations up to date "
                      f"({len(applied)} applied now).")
            except Exception:
                logger.exception(
                    "[KAT] Auto-migration failed; continuing "
                    "startup. Run: "
                    "python -m kat_market.database.migrate")
        else:
            print("[KAT] KAT_AUTO_MIGRATE=0: skipping "
                  "auto-migration. Run migrations explicitly: "
                  "python -m kat_market.database.migrate")
        # Connect Neon first.
        await initialize_database()
        print("[KAT] Connected to Neon PostgreSQL.")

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
            "kat_market.cogs.multi_server",
            "kat_market.cogs.network",
            "kat_market.cogs.shop_ui",
            "kat_market.cogs.experience",
            "kat_market.cogs.notifications",
            "kat_market.cogs.set_config",
            "kat_market.cogs.dashboard",
            "kat_market.cogs.registry",
            "kat_market.cogs.access_control",
            "kat_market.cogs.creator_panel",
            "kat_market.cogs.partner_owner",
            "kat_market.cogs.role_panels",
            "kat_market.cogs.market_setup",
            # Staff approval buttons/commands. Loaded after the
            # marketplace cog; re-registers pending review views
            # from Neon in cog_load.
            "kat_market.cogs.vehicle_review",
        ]

        for extension in extensions:
            await self.load_extension(extension)
            self.loaded_extensions.append(extension)
            print(f"[KAT] Loaded: {extension}")

        print(f"[KAT] Loaded all {len(self.loaded_extensions)} "
              "configured extensions.")
        # Five-command architecture (V30): only /kat /owner
        # /staff /set /guide are public entry points. Backend
        # services remain; set KAT_FIVE_COMMAND_MODE=0 to
        # restore shortcut commands.
        import os as _os
        if _os.getenv("KAT_FIVE_COMMAND_MODE", "1") != "0":
            _keep = {"kat", "admin", "set", "guide",
                     "administration", "realcash",
                     "katcontrol", "applyforbot", "market", "ping",
                     "activatebot"}
            for _cmd in list(self.tree.get_commands()):
                if _cmd.name not in _keep:
                    self.tree.remove_command(_cmd.name)
            print("[KAT] Command mode: "
                  + ", ".join(sorted(
                      c.name for c in self.tree.get_commands())))
        # GLOBAL registration only: every installed guild gets the
        # same commands. Never copy commands to a guild in
        # production -- that creates a duplicate guild-scoped set
        # and was why commands appeared only in the home server.
        try:
            synced = await self.tree.sync()
            self.command_sync_status = "global_ok"
            self.command_sync_count = len(synced)
            self.command_sync_error = None
            print(f"[KAT] Globally synchronized {len(synced)} "
                  "application commands.")
        except Exception as exc:
            self.command_sync_status = "global_failed"
            self.command_sync_error = f"{type(exc).__name__}: {exc}"
            logger.exception(
                "[KAT] GLOBAL command synchronisation FAILED. "
                "Commands will not appear in new servers until "
                "this succeeds.")
        # One-time cleanup: remove stale guild-scoped duplicates
        # left by older versions in the configured home guild.
        guild_id = Config.get_guild_id()
        if guild_id:
            try:
                guild = discord.Object(id=guild_id)
                self.tree.clear_commands(guild=guild)
                await self.tree.sync(guild=guild)
                print("[KAT] Cleared stale guild-scoped command "
                      "duplicates from home guild.")
            except discord.Forbidden:
                print("[KAT] Guild duplicate cleanup skipped: "
                      "missing access to home guild "
                      "(global commands unaffected).")
            except Exception:
                logger.exception(
                    "[KAT] Guild duplicate cleanup failed "
                    "(global commands unaffected).")

    async def on_ready(self):
        print(f"KAT Market online: {self.user}")

        await self.change_presence(
            activity=discord.Game(
                name="KAT Market | /kat"
            )
        )

        # Run initial server sync after Discord is ready.
        if not self.server_sync_complete:
            try:
                await sync_connected_servers(self.guilds)
                self.server_sync_complete = True
                print(f"[KAT] Connected to {len(self.guilds)} "
                      "Discord guilds.")
                print("[KAT] Server registrations completed.")
                print("[KAT] Background workers started.")
                print("[KAT] Bot ready.")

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
            # Notify guild owner; never auto-create channels or
            # change permissions.
            try:
                owner = guild.owner or await self.fetch_user(
                    guild.owner_id)
                await owner.send(
                    f"🐱 **Welcome to KAT Market!**\n"
                    f"Your server **{guild.name}** is connected!\n"
                    "Let's get your marketplace ready — only a "
                    "few simple steps.\n"
                    "🚀 An administrator should run `/setup` "
                    "in the server to start.")
            except Exception:
                logger.info(
                    "[KAT] Could not DM owner of %s", guild.id)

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
