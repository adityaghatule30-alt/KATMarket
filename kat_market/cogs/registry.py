"""Central registry search + HQ dashboard (V26)."""

import discord
from discord import app_commands
from discord.ext import commands

from kat_market import ui
from kat_market.database.connection import get_pool
from kat_market.services import registry
from kat_market.utils.interactions import safe_defer, safe_respond


class Registry(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(
        name="find",
        description="Find a KAT record by ID, e.g. KAT-DEAL-000184")
    @app_commands.guild_only()
    @app_commands.describe(record_id="Permanent KAT ID")
    async def find(self, interaction, record_id: str):
        if not await safe_defer(interaction, ephemeral=True):
            return
        is_staff = interaction.user.guild_permissions.administrator
        try:
            record = await registry.find(
                get_pool(), public_id_value=record_id,
                requester_discord_id=interaction.user.id,
                is_staff=is_staff)
        except ValueError as exc:
            return await safe_respond(
                interaction, embed=ui.error("Invalid ID", str(exc)))
        if not record:
            return await safe_respond(
                interaction,
                embed=ui.info(
                    "Record not found",
                    f"No accessible record for `{record_id}`."))
        lines = [
            f"**ID:** `{record['public_id']}`",
            f"**Type:** {record.get('record_type')}",
            f"**Status:** {record.get('status')}",
        ]
        if record.get("item_name") or record.get("title"):
            lines.append(
                f"**Item:** {record.get('item_name') or record.get('title')}")
        if record.get("final_price"):
            lines.append(
                f"**Final Price:** {int(record['final_price']):,} "
                f"{record.get('currency') or 'GC'}")
        if record.get("listing_public_id"):
            lines.append(
                f"**Listing:** `{record['listing_public_id']}`")
        if record.get("origin_guild_id"):
            lines.append(
                f"**Origin Server:** `{record['origin_guild_id']}`")
        created = record.get("completed_at") or \
            record.get("created_at")
        if created:
            lines.append(f"**Date:** {str(created)[:19]}")
        if record.get("seller_discord_id"):
            lines.append(
                f"**Seller:** <@{record['seller_discord_id']}>")
        if record.get("buyer_discord_id"):
            lines.append(
                f"**Buyer:** <@{record['buyer_discord_id']}>")
        await safe_respond(
            interaction,
            embed=ui.embed("🏛️ KAT Central Record",
                           "\n".join(lines)))

    @app_commands.command(
        name="hq", description="Central HQ dashboard (admin)")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def hq(self, interaction):
        if not await safe_defer(interaction, ephemeral=True):
            return
        if not interaction.user.guild_permissions.administrator:
            return await safe_respond(
                interaction, embed=ui.error("Admins only"))
        pool = get_pool()

        async def count(query):
            try:
                return int(await pool.fetchval(query) or 0)
            except Exception:
                return 0

        embed = ui.embed(
            "🏛️ KAT Central Headquarters",
            "One main server. One permanent registry.")
        embed.add_field(name="🌐 Connected servers", value=str(
            await count("SELECT COUNT(*) FROM connected_servers")))
        embed.add_field(name="📋 Central records", value=str(
            await count("SELECT COUNT(*) FROM central_records")))
        embed.add_field(name="✅ Verified deals", value=str(
            await count("SELECT COUNT(*) FROM deal_registry")))
        embed.add_field(name="⏳ Pending announcements", value=str(
            await count("SELECT COUNT(*) FROM central_outbox "
                        "WHERE status='PENDING'")))
        embed.add_field(name="🚗 Pending listings", value=str(
            await count("SELECT COUNT(*) FROM vehicle_listings "
                        "WHERE status='PENDING'")))
        await safe_respond(interaction, embed=embed)


async def setup(bot):
    await bot.add_cog(Registry(bot))
