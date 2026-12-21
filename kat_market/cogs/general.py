
import logging

import discord
from discord import app_commands
from discord.ext import commands

from kat_market.database.connection import get_pool
from kat_market.services.profiles import ensure_member_profile
from kat_market.utils.interactions import (
    safe_defer)

logger = logging.getLogger(__name__)


class General(commands.Cog):

    def __init__(self, bot):
        self.bot = bot

    # -------------------------
    # PING COMMAND
    # -------------------------

    @app_commands.command(
        name="ping",
        description="Check KAT Market bot latency."
    )
    async def ping(self, interaction: discord.Interaction):

        latency = round(self.bot.latency * 1000)

        await interaction.response.send_message(
            f"🏓 Pong! Latency: `{latency} ms`"
        )

    @app_commands.command(
        name="help",
        description="KAT Market help and command list."
    )
    async def help_cmd(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            "**KAT Market**\n"
            "\u2022 `/kat` \u2014 everything: Marketplace (sell & "
            "browse), Middleman, Coins, Shop, Events, Network, "
            "Security, KAT LIFE\n"
            "\u2022 `/kat` \u2192 Help \u2192 Ask KAT AI\n"
            "\u2022 `/guide` \u2014 getting started\n"
            "Admin: `/admin` \u00b7 Admins: `/set` configures "
            "this server.",
            ephemeral=True)

    @app_commands.command(
        name="guide",
        description="Getting started with KAT Market."
    )
    async def guide(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            "**Getting started**\n"
            "1. `/kat` -> Marketplace -> Sell an Item, or "
            "browse a category.\n"
            "2. Staff verify your listing; licence/evidence "
            "stays private.\n"
            "3. Approved listings go public and appear in "
            "`/kat` -> KAT Network.\n"
            "4. Big deal? `/kat` -> Middleman. Scam? `/kat` "
            "-> Security -> Report a Scam.\n"
            "5. Need help? `/kat` -> Help -> Ask KAT AI.",
            ephemeral=True)

    # -------------------------
    # PROFILE COMMAND
    # -------------------------

    @app_commands.command(
        name="profile",
        description="Your premium KAT Market profile."
    )
    @app_commands.guild_only()
    async def profile(self, interaction: discord.Interaction,
                      user: discord.User = None):
        target = user or interaction.user
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            await ensure_member_profile(target, interaction.guild_id)
            from kat_market.cogs.shop_ui import (
                ProfileView, profile_embed)
            from kat_market.services import profile as ps
            data = await ps.profile_data(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=target.id)
            if target.id != interaction.user.id and not (
                    data["custom"].get("is_public", True)):
                await interaction.followup.send(
                    "This profile is private.", ephemeral=True)
                return
            await interaction.followup.send(
                embed=profile_embed(target, data),
                view=ProfileView(target), ephemeral=True)
        except Exception:
            logger.exception("[KAT] Profile command failed")
            await interaction.followup.send(
                "Could not load profile. Please try again.",
                ephemeral=True)

    # -------------------------
    # CONNECTED SERVERS COMMAND
    # -------------------------

    @app_commands.command(
        name="servers",
        description="View all KAT Market connected servers."
    )
    async def servers(self, interaction: discord.Interaction):

        await safe_defer(interaction, 
            ephemeral=True,
            thinking=True
        )

        try:
            if not await self.bot.is_owner(interaction.user):
                await interaction.followup.send(
                    "⛔ Only the KAT Market bot owner can use this command.",
                    ephemeral=True
                )
                return

            pool = get_pool()

            rows = await pool.fetch(
                """
                SELECT
                    s.guild_name,
                    s.guild_id,
                    s.server_status,
                    s.setup_status,
                    COALESCE(
                        a.access_status,
                        'UNKNOWN'
                    ) AS access_status,
                    s.last_seen_at
                FROM connected_servers s
                LEFT JOIN server_access_control a
                    ON a.guild_id = s.guild_id
                ORDER BY s.last_seen_at DESC
                LIMIT 10
                """
            )

            total = await pool.fetchval(
                "SELECT COUNT(*) FROM connected_servers"
            )

            description = ""

            for row in rows:

                if row["last_seen_at"]:
                    last_seen = int(
                        row["last_seen_at"].timestamp()
                    )
                    seen_text = f"<t:{last_seen}:R>"
                else:
                    seen_text = "Unknown"

                description += (
                    f"**{row['guild_name']}**\n"
                    f"ID: `{row['guild_id']}`\n"
                    f"Status: `{row['server_status']}`\n"
                    f"Access: `{row['access_status']}`\n"
                    f"Setup: `{row['setup_status']}`\n"
                    f"Last seen: {seen_text}\n\n"
                )

            if not description:
                description = "No connected servers found."

            embed = discord.Embed(
                title="🌐 KAT MARKET — CONNECTED SERVERS",
                description=description,
                color=discord.Color.blurple()
            )

            embed.set_footer(
                text=f"Total connected server records: {total}"
            )

            await interaction.followup.send(
                embed=embed,
                ephemeral=True
            )

        except Exception:
            logger.exception("[KAT] Server list command failed")

            await interaction.followup.send(
                "⚠️ Could not load the connected servers.",
                ephemeral=True
            )


async def setup(bot):
    await bot.add_cog(General(bot))
