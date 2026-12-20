"""Ops + WhatsApp commands (Milestone I)."""

import logging

import discord
from discord import app_commands
from discord.ext import commands

from kat_market.database.connection import get_pool
from kat_market.services import ops as ops_service
from kat_market.services import whatsapp as whatsapp_service
from kat_market.services.staff_permissions import has_permission
from kat_market.utils.interactions import (
    metrics_lines, safe_defer)

logger = logging.getLogger("kat_market.ops_cog")


class OpsWhatsapp(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        ops_service.install_redacted_logging()

    async def _is_staff(self, interaction, permission="SYSTEM_MANAGE") -> bool:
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

    ops_group = app_commands.Group(
        name="ops", description="KAT operations (staff).")
    whatsapp_group = app_commands.Group(
        name="whatsapp", description="WhatsApp notifications.")

    @ops_group.command(
        name="health", description="Staff: system health check.")
    @app_commands.guild_only()
    async def health(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        health = await ops_service.health_check(get_pool())
        latency = round(self.bot.latency * 1000)
        embed = discord.Embed(
            title="🩺 KAT Health",
            description="\n".join(
                [f"Discord latency: {latency}ms"]
                + [f"{k}: {v}" for k, v in health.items()]
                + ["", "**Interaction reliability (since restart)**"]
                + metrics_lines()),
            color=discord.Color.green())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @ops_group.command(
        name="stuck", description="Staff: stuck pending listings.")
    @app_commands.guild_only()
    async def stuck(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        result = await ops_service.stuck_listings(
            get_pool(), guild_id=interaction.guild_id)
        lines = [f"🚗 Car #{r['id']} {r['car_name']} "
                 f"({str(r['created_at'])[:10]})"
                 for r in result["cars"]]
        lines += [f"🛒 {r['category']} #{r['id']} {r['title']}"
                  for r in result["marketplace"]]
        embed = discord.Embed(
            title="⏳ Stuck Pending Listings (>48h)",
            description="\n".join(lines) or "Nothing stuck. 🎉",
            color=discord.Color.orange())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @whatsapp_group.command(
        name="opt-in",
        description="Opt in to WhatsApp notifications.")
    @app_commands.guild_only()
    async def opt_in(
        self, interaction: discord.Interaction, phone_number: str
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            await whatsapp_service.set_optin(
                get_pool(), guild_id=interaction.guild_id,
                discord_user_id=interaction.user.id,
                phone_number=phone_number, opted_in=True)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        configured = whatsapp_service.whatsapp_configured()
        await interaction.followup.send(
            "✅ Opted in to WhatsApp deal/event/support updates."
            + ("" if configured else
               " (WhatsApp sending is not configured yet; your "
               "preference is saved.)"),
            ephemeral=True)

    @whatsapp_group.command(
        name="opt-out", description="Opt out of WhatsApp updates.")
    @app_commands.guild_only()
    async def opt_out(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        await whatsapp_service.set_optin(
            get_pool(), guild_id=interaction.guild_id,
            discord_user_id=interaction.user.id,
            phone_number="", opted_in=False)
        await interaction.followup.send(
            "✅ Opted out. Discord remains your main channel.",
            ephemeral=True)


async def setup(bot):
    await bot.add_cog(OpsWhatsapp(bot))
