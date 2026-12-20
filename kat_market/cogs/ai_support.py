"""KAT AI + Errors & Fixes commands (Milestone H)."""

import logging
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from kat_market.ai.companion import ask_kat, get_settings, update_settings
from kat_market.database.connection import get_pool
from kat_market.services import support as support_service
from kat_market.services.staff_permissions import has_permission
from kat_market.utils.interactions import (
    safe_defer)

logger = logging.getLogger("kat_market.ai_support_cog")


class AiSupport(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def _is_staff(self, interaction, permission="SUPPORT_MANAGE") -> bool:
        user = interaction.user
        role_ids = [r.id for r in (getattr(user, "roles", None) or [])]
        perms = getattr(user, "guild_permissions", None)
        is_admin = bool(perms and perms.administrator) or (
            interaction.guild is not None
            and user.id == interaction.guild.owner_id)
        try:
            return await has_permission(
                get_pool(), guild_id=interaction.guild_id,
                user_id=user.id, role_ids=role_ids,
                permission_key=permission,
                is_administrator=is_admin)
        except Exception:
            return False

    support_group = app_commands.Group(
        name="support", description="Errors & Fixes support.")
    ai_group = app_commands.Group(
        name="kat-ai", description="KAT AI settings (staff).")

    @app_commands.command(
        name="ask", description="Ask KAT AI (AI companion).")
    @app_commands.guild_only()
    async def ask(
        self, interaction: discord.Interaction, question: str
    ):
        await safe_defer(interaction, thinking=True)
        try:
            reply = await ask_kat(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id,
                channel_id=interaction.channel_id, question=question)
        except ValueError as error:
            await interaction.followup.send(
                f"🤖 {error}", ephemeral=True)
            return
        await interaction.followup.send(reply[:1900])

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        """Mention/reply conversations only; passive analysis OFF.

        Requires Message Content intent; without it this simply
        never sees content and /ask remains the entry point.
        """
        if message.author.bot or message.guild is None:
            return
        mentioned = self.bot.user in message.mentions
        replied = bool(
            message.reference and message.reference.resolved
            and getattr(message.reference.resolved, "author", None)
            == self.bot.user)
        if not mentioned and not replied:
            return
        try:
            settings = await get_settings(
                get_pool(), guild_id=message.guild.id)
        except Exception:
            return
        if settings["mode"] == "off":
            return
        enabled = [str(c) for c in settings["enabled_channel_ids"]]
        if settings["mode"] == "smart" and enabled and str(
                message.channel.id) not in enabled:
            return
        question = message.content.replace(
            f"<@{self.bot.user.id}>", "").replace(
            f"<@!{self.bot.user.id}>", "").strip()
        if not question:
            question = "hi!"
        try:
            reply = await ask_kat(
                get_pool(), guild_id=message.guild.id,
                user_discord_id=message.author.id,
                channel_id=message.channel.id, question=question)
        except ValueError as error:
            await message.reply(f"🤖 {error}", mention_author=False)
            return
        except Exception:
            logger.exception("KAT AI mention handling failed.")
            return
        await message.reply(reply[:1900], mention_author=False)

    @ai_group.command(
        name="settings", description="Staff: KAT AI mode/budget.")
    @app_commands.guild_only()
    @app_commands.choices(mode=[
        app_commands.Choice(name=m.title(), value=m)
        for m in ("mention", "smart", "off")
    ])
    async def ai_settings(
        self, interaction: discord.Interaction,
        mode: Optional[app_commands.Choice[str]] = None,
        daily_budget: Optional[int] = None,
        monthly_budget: Optional[int] = None,
        personality_note: Optional[str] = None,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        row = await update_settings(
            get_pool(), guild_id=interaction.guild_id,
            actor_discord_id=interaction.user.id,
            mode=mode.value if mode else None,
            daily_budget=daily_budget, monthly_budget=monthly_budget,
            personality_note=personality_note)
        await interaction.followup.send(
            f"🤖 KAT AI mode: **{row['mode']}** · daily budget "
            f"{row['daily_budget']} · monthly {row['monthly_budget']}. "
            "Passive channel analysis stays off.",
            ephemeral=True)

    @support_group.command(
        name="submit", description="Report an error/issue privately.")
    @app_commands.guild_only()
    async def support_submit(
        self, interaction: discord.Interaction, title: str,
        description: str,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            report = await support_service.submit_report(
                get_pool(), guild_id=interaction.guild_id,
                reporter_discord_id=interaction.user.id,
                title=title, description=description)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"🛠️ Report received. **Report ID #{report['id']}** — "
            "staff will investigate privately and update you. "
            "Reply anytime with `/support reply`.",
            ephemeral=True)

    @support_group.command(
        name="reply", description="Reply on your support report.")
    @app_commands.guild_only()
    async def support_reply(
        self, interaction: discord.Interaction, report_id: int,
        message: str,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        staff = await self._is_staff(interaction)
        try:
            await support_service.add_message(
                get_pool(), guild_id=interaction.guild_id,
                report_id=report_id,
                author_discord_id=interaction.user.id,
                content=message, is_staff=staff)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            "✅ Reply added to the report history.", ephemeral=True)

    @support_group.command(
        name="confirm",
        description="Confirm whether the fix worked.")
    @app_commands.guild_only()
    async def support_confirm(
        self, interaction: discord.Interaction, report_id: int,
        worked: bool,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            row = await support_service.member_confirm(
                get_pool(), guild_id=interaction.guild_id,
                report_id=report_id,
                reporter_discord_id=interaction.user.id,
                worked=worked)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            "✅ Glad it works! Report closed." if worked
            else "🔁 Sent back to staff for another look.",
            ephemeral=True)

    @support_group.command(
        name="my-reports", description="Your support reports.")
    @app_commands.guild_only()
    async def support_mine(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        rows = await support_service.my_reports(
            get_pool(), guild_id=interaction.guild_id,
            reporter_discord_id=interaction.user.id)
        embed = discord.Embed(
            title="🛠️ My Support Reports",
            description="\n".join(
                f"**#{r['id']} {r['title']}** · {r['status']}"
                for r in rows) or "No reports yet.",
            color=discord.Color.blue())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @support_group.command(
        name="staff-update",
        description="Staff: update a support report.")
    @app_commands.guild_only()
    @app_commands.choices(status=[
        app_commands.Choice(name=s.replace("_", " ").title(), value=s)
        for s in support_service.STATUSES
    ])
    async def support_staff(
        self, interaction: discord.Interaction, report_id: int,
        status: app_commands.Choice[str],
        resolution: Optional[str] = None,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        try:
            if status.value == "CLOSED":
                row = await support_service.staff_close(
                    get_pool(), guild_id=interaction.guild_id,
                    report_id=report_id,
                    staff_discord_id=interaction.user.id,
                    reason=resolution or "")
            else:
                row = await support_service.staff_update(
                    get_pool(), guild_id=interaction.guild_id,
                    report_id=report_id,
                    staff_discord_id=interaction.user.id,
                    status=status.value, resolution=resolution)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        # DM the reporter with the update.
        try:
            user = self.bot.get_user(
                int(row["reporter_discord_id"])) or \
                await self.bot.fetch_user(
                    int(row["reporter_discord_id"]))
            await user.send(
                f"🛠️ Support report #{report_id} update: "
                f"**{row['status']}**"
                + (f" — {resolution}" if resolution else "")
                + (" Please confirm with `/support confirm`."
                   if row["status"] == "RESOLVED" else ""))
        except Exception:
            pass
        await interaction.followup.send(
            f"✅ Report #{report_id} → {row['status']}.",
            ephemeral=True)


async def setup(bot):
    await bot.add_cog(AiSupport(bot))
