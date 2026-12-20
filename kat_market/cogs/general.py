
import logging

import discord
from discord import app_commands
from discord.ext import commands

from kat_market.database.connection import get_pool
from kat_market.services.profiles import ensure_member_profile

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
            "\u2022 `/market` \u2014 buy & sell cars, skins, property, "
            "businesses\n"
            "\u2022 `/profile` \u2014 your KAT profile\n"
            "\u2022 `/community hub` \u2014 donations, tickets, help\n"
            "\u2022 `/network search` \u2014 listings across connected "
            "servers\n"
            "\u2022 `/ask` \u2014 chat with KAT AI\n"
            "\u2022 `/guide` \u2014 getting started\n"
            "Admins: `/setup` configures this server.",
            ephemeral=True)

    @app_commands.command(
        name="guide",
        description="Getting started with KAT Market."
    )
    async def guide(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            "**Getting started**\n"
            "1. `/market` -> pick a category -> Sell or Search.\n"
            "2. Staff verify your listing; licence/evidence "
            "stays private.\n"
            "3. Approved listings go public; share across "
            "servers with `/network share`.\n"
            "4. Need help? `/community ticket` or `/help`.",
            ephemeral=True)

    # -------------------------
    # PROFILE COMMAND
    # -------------------------

    @app_commands.command(
        name="profile",
        description="View your KAT Market profile."
    )
    async def profile(self, interaction: discord.Interaction):

        await interaction.response.defer(
            ephemeral=True,
            thinking=True
        )

        try:
            await ensure_member_profile(
                interaction.user,
                interaction.guild_id
            )

            pool = get_pool()

            row = await pool.fetchrow(
                """
                SELECT
                    discord_user_id,
                    kat_member_code,
                    username,
                    global_name,
                    account_status,
                    reputation_points,
                    created_at
                FROM member_profiles
                WHERE discord_user_id = $1
                """,
                str(interaction.user.id)
            )

            if row is None:
                await interaction.followup.send(
                    "⚠️ Could not find your profile.",
                    ephemeral=True
                )
                return

            display_name = (
                row["global_name"]
                or row["username"]
                or interaction.user.name
            )

            embed = discord.Embed(
                title="🐱 KAT MARKET — MEMBER PROFILE",
                color=discord.Color.blurple()
            )

            embed.set_thumbnail(
                url=interaction.user.display_avatar.url
            )

            embed.add_field(
                name="Member",
                value=display_name,
                inline=True
            )

            embed.add_field(
                name="Member Code",
                value=f"`{row['kat_member_code']}`",
                inline=True
            )

            embed.add_field(
                name="Reputation",
                value=str(row["reputation_points"]),
                inline=True
            )

            embed.add_field(
                name="Account Status",
                value=str(row["account_status"]),
                inline=True
            )

            embed.add_field(
                name="Registered",
                value=f"<t:{int(row['created_at'].timestamp())}:D>",
                inline=True
            )

            await interaction.followup.send(
                embed=embed,
                ephemeral=True
            )

        except Exception:
            logger.exception("[KAT] Profile command failed")

            await interaction.followup.send(
                "⚠️ Could not load your profile. Please try again.",
                ephemeral=True
            )

    # -------------------------
    # CONNECTED SERVERS COMMAND
    # -------------------------

    @app_commands.command(
        name="servers",
        description="View all KAT Market connected servers."
    )
    async def servers(self, interaction: discord.Interaction):

        await interaction.response.defer(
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
