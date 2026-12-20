"""KAT Home, daily, achievements, staff center (V18)."""

import discord
from discord import app_commands
from discord.ext import commands

from kat_market import ui
from kat_market.database.connection import get_pool
from kat_market.services import experience as xp_service
from kat_market.services import profile as profile_service
from kat_market.services.economy import claim_daily, get_wallet


class HomeView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=600)

    async def _hint(self, interaction, text):
        await interaction.response.send_message(text, ephemeral=True)

    @discord.ui.button(label="Marketplace", emoji="🚗",
                       style=discord.ButtonStyle.primary)
    async def market(self, interaction, button):
        await self._hint(interaction, "Open `/market` to trade.")

    @discord.ui.button(label="Profile", emoji="🐱")
    async def profile(self, interaction, button):
        await self._hint(interaction, "Open `/profile`.")

    @discord.ui.button(label="Shop", emoji="🛒",
                       style=discord.ButtonStyle.success)
    async def shop(self, interaction, button):
        await self._hint(interaction, "Open `/shop`.")

    @discord.ui.button(label="Daily", emoji="🎁")
    async def daily(self, interaction, button):
        await self._hint(interaction, "Claim with `/daily`.")

    @discord.ui.button(label="Help", emoji="❓")
    async def help_btn(self, interaction, button):
        await self._hint(interaction, "Open `/help` or `/guide`.")


class Experience(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(
        name="home", description="🐱 KAT Market home dashboard")
    @app_commands.guild_only()
    async def home(self, interaction):
        pool = get_pool()
        wallet = await get_wallet(
            pool, guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
        data = await profile_service.profile_data(
            pool, guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
        level, bar, _ = ui.xp_bar(int(wallet.get("xp") or 0))
        embed = ui.embed(
            f"🐱 Welcome back, {interaction.user.display_name}!",
            f"{ui.greeting()}\nYour marketplace is ready. "
            "What are we doing today?",
            thumbnail=interaction.user.display_avatar.url)
        embed.add_field(name="🪙 Wallet",
                        value=ui.coins(wallet["balance"]))
        embed.add_field(name="⭐ Level",
                        value=f"{level}\n{bar}")
        embed.add_field(name="📦 Active Listings",
                        value=str(data["stats"]["active_listings"]))
        embed.add_field(name="🔥 Daily Streak",
                        value=str(wallet.get("daily_streak") or 0))
        await interaction.response.send_message(
            embed=embed, view=HomeView(), ephemeral=True)

    @app_commands.command(
        name="daily", description="🎁 Claim your daily reward")
    @app_commands.guild_only()
    async def daily(self, interaction):
        pool = get_pool()
        try:
            result = await claim_daily(
                pool, guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id)
        except ValueError as exc:
            return await interaction.response.send_message(
                embed=ui.info("Daily already claimed", str(exc)),
                ephemeral=True)
        await xp_service.award_xp(
            pool, guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id,
            source="daily_claim",
            idempotency_key=(
                f"daily:{interaction.guild_id}:"
                f"{interaction.user.id}:{result.get('streak')}"))
        embed = ui.success(
            "Mission completed! 🎁",
            f"+{result['amount']:,} KAT Coins\n"
            f"🔥 Streak: {result['streak']} day(s)\n"
            "Come back tomorrow to keep it going!")
        await interaction.response.send_message(
            embed=embed, ephemeral=True)

    @app_commands.command(
        name="achievements", description="🏅 Your achievements")
    @app_commands.guild_only()
    async def achievements(self, interaction):
        pool = get_pool()
        data = await profile_service.profile_data(
            pool, guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
        unlocked = await xp_service.check_achievements(
            pool, guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id,
            stats=data["stats"])
        rows = await xp_service.achievements(
            pool, guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
        lines = []
        for row in rows:
            mark = "✅" if row.get("unlocked_at") else "🔒"
            lines.append(
                f"{mark} {row['icon']} **{row['name']}** — "
                f"{row['description']}")
        embed = ui.embed("🏅 Achievements", "\n".join(lines))
        if unlocked:
            embed.description = (
                f"🎉 Newly unlocked: {', '.join(unlocked)}\n\n"
                + embed.description)
        await interaction.response.send_message(
            embed=embed, ephemeral=True)

    @app_commands.command(
        name="staff-center",
        description="Staff control center (admin)")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def staff_center(self, interaction):
        if not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message(
                embed=ui.error("Admins only"), ephemeral=True)
        pool = get_pool()
        gid = str(interaction.guild_id)

        async def count(query):
            try:
                return int(await pool.fetchval(query, gid) or 0)
            except Exception:
                return 0

        embed = ui.embed("🛡️ Staff Control Center",
                         "Permission-aware queues at a glance.")
        embed.add_field(name="🚗 Pending vehicles", value=str(
            await count("SELECT COUNT(*) FROM vehicle_listings "
                        "WHERE guild_id=$1 AND status='PENDING'")))
        embed.add_field(name="📦 Pending listings", value=str(
            await count("SELECT COUNT(*) FROM marketplace_listings "
                        "WHERE guild_id=$1 AND status='PENDING'")))
        embed.add_field(name="🎫 Open tickets", value=str(
            await count("SELECT COUNT(*) FROM support_reports "
                        "WHERE guild_id=$1 AND status NOT IN "
                        "('RESOLVED','CLOSED')")))
        embed.add_field(name="💝 Pending donations", value=str(
            await count("SELECT COUNT(*) FROM donations "
                        "WHERE guild_id=$1 AND status="
                        "'PENDING_VERIFICATION'")))
        embed.add_field(name="📣 Pending ads", value=str(
            await count("SELECT COUNT(*) FROM advertisements "
                        "WHERE guild_id=$1 AND status='PENDING_REVIEW'")))
        embed.add_field(name="⚠️ Failed actions", value=str(
            await count("SELECT COUNT(*) FROM discord_action_queue "
                        "WHERE guild_id=$1 AND status='FAILED'")))
        await interaction.response.send_message(
            embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Experience(bot))
