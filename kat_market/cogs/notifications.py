"""Notification preferences/history/admin + DM worker (V19)."""

import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands, tasks

from kat_market import ui
from kat_market.database.connection import get_pool
from kat_market.services import giveaways, notifications
from kat_market.services.staff_permissions import has_permission
from kat_market.utils.interactions import (
    safe_defer, safe_edit_original)

logger = logging.getLogger("kat_market.notifications")


class Notifications(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.worker.start()

    def cog_unload(self):
        self.worker.cancel()

    @tasks.loop(seconds=30)
    async def worker(self):
        try:
            pool = get_pool()
            deliveries = await notifications.claim_deliveries(pool)
            for delivery in deliveries:
                event = delivery["event"]
                if delivery["channel"] != "DISCORD_DM":
                    # WhatsApp delivery handled independently;
                    # mark failed-retry if not configured.
                    await notifications.mark_delivery(
                        pool, delivery_id=delivery["id"],
                        success=False,
                        error="WhatsApp not configured for user",
                        permanent=True)
                    continue
                try:
                    user = await self.bot.fetch_user(
                        int(event["recipient_discord_id"]))
                    embed = ui.embed(event["title"], event["body"])
                    await user.send(embed=embed)
                    await notifications.mark_delivery(
                        pool, delivery_id=delivery["id"],
                        success=True)
                except discord.Forbidden:
                    # DMs closed/blocked: permanent, keep history.
                    await notifications.mark_delivery(
                        pool, delivery_id=delivery["id"],
                        success=False, error="DMs disabled/blocked",
                        permanent=True)
                except discord.HTTPException as exc:
                    await notifications.mark_delivery(
                        pool, delivery_id=delivery["id"],
                        success=False, error=str(exc),
                        permanent=exc.status == 404)
                except Exception as exc:  # noqa: BLE001
                    await notifications.mark_delivery(
                        pool, delivery_id=delivery["id"],
                        success=False, error=str(exc))
        except Exception:
            logger.exception("Notification worker failed")

    @worker.before_loop
    async def before_worker(self):
        await self.bot.wait_until_ready()

    group = app_commands.Group(
        name="notifications",
        description="DM notification preferences")

    @group.command(name="preferences",
                   description="View notification preferences")
    @app_commands.guild_only()
    async def prefs(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        prefs = await notifications.preferences(
            get_pool(), guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
        lines = [
            f"{'🔔' if v['discord_dm'] else '🔕'} {k}"
            for k, v in prefs.items()]
        await safe_edit_original(interaction, 
            embed=ui.embed(
                "🔔 Notification Preferences",
                "\n".join(lines)
                + "\n\nChange: `/notifications set "
                  "category:EVENTS enabled:false`"))

    @group.command(name="set", description="Enable/disable a category")
    @app_commands.guild_only()
    async def set_pref(self, interaction, category: str,
                       enabled: bool):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            await notifications.set_preference(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id,
                category=category.upper(), discord_dm=enabled)
        except ValueError as exc:
            return await safe_edit_original(interaction, 
                embed=ui.error("Invalid", str(exc)))
        await safe_edit_original(interaction, 
            embed=ui.success(
                f"{category.upper()} "
                f"{'enabled 🔔' if enabled else 'disabled 🔕'}"))

    @group.command(name="history",
                   description="Your notification history")
    @app_commands.guild_only()
    async def history(self, interaction, page: int = 1):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        rows = await notifications.history(
            get_pool(), user_discord_id=interaction.user.id,
            limit=10, offset=max(0, page - 1) * 10)
        lines = [
            f"{'•' if r.get('is_read') else '🆕'} **{r['title']}** "
            f"({r['category']}, {r.get('delivery_status') or '—'}, "
            f"{str(r['created_at'])[:10]})"
            for r in rows]
        await safe_edit_original(interaction, 
            embed=ui.embed(
                "📬 Notification History",
                "\n".join(lines) or "No notifications yet."))
        await notifications.mark_all_read(
            get_pool(), user_discord_id=interaction.user.id)

    @group.command(name="admin",
                   description="Staff: notification queue stats")
    @app_commands.guild_only()
    async def admin(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        member = interaction.user
        allowed = await has_permission(
            get_pool(), guild_id=interaction.guild_id,
            user_id=member.id,
            role_ids=[r.id for r in member.roles],
            permission_key="SYSTEM_MANAGE",
            is_administrator=member.guild_permissions.administrator)
        if not allowed:
            return await safe_edit_original(interaction, 
                embed=ui.error("SYSTEM_MANAGE required"))
        stats = await notifications.stats(
            get_pool(), guild_id=interaction.guild_id)
        await safe_edit_original(interaction, 
            embed=ui.embed("🔔 Notification Queue", str(stats)))

    @app_commands.command(name="giveaway-enter",
                          description="Enter a giveaway")
    @app_commands.guild_only()
    async def giveaway_enter(self, interaction, id: int):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            giveaway = await giveaways.enter(
                get_pool(), giveaway_id=id,
                user_discord_id=interaction.user.id)
        except ValueError as exc:
            return await safe_edit_original(interaction, 
                embed=ui.error("Giveaway", str(exc)))
        await safe_edit_original(interaction, 
            embed=ui.success(
                "You're in! 🎉",
                f"**{giveaway['title']}** — {giveaway['prize']}"))

    @app_commands.command(name="giveaway-claim",
                          description="Claim your giveaway prize")
    @app_commands.guild_only()
    async def giveaway_claim(self, interaction, id: int):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            giveaway = await giveaways.claim(
                get_pool(), giveaway_id=id,
                user_discord_id=interaction.user.id)
        except ValueError as exc:
            return await safe_edit_original(interaction, 
                embed=ui.error("Claim", str(exc)))
        await safe_edit_original(interaction, 
            embed=ui.success(
                "Prize delivered ✅",
                f"{giveaway['prize']} from {giveaway['title']}"))

    @app_commands.command(
        name="giveaway-create",
        description="Staff: create/end a giveaway")
    @app_commands.guild_only()
    @app_commands.describe(action="create or end", title="Title",
                           prize="Prize text",
                           prize_coins="Coin prize",
                           id="Giveaway ID to end")
    async def giveaway_create(self, interaction, action: str,
                              title: str = None, prize: str = None,
                              prize_coins: int = 0, id: int = None):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not interaction.user.guild_permissions.administrator:
            return await safe_edit_original(interaction, 
                embed=ui.error("Admins only"))
        pool = get_pool()
        try:
            if action == "create":
                giveaway = await giveaways.create(
                    pool, guild_id=interaction.guild_id,
                    title=title, prize=prize,
                    prize_coins=prize_coins,
                    created_by=interaction.user.id)
                text = (f"Giveaway #{giveaway['id']} created. "
                        f"Members enter with `/giveaway-enter "
                        f"id:{giveaway['id']}`")
            elif action == "end" and id:
                result = await giveaways.end(
                    pool, giveaway_id=id,
                    actor_discord_id=interaction.user.id)
                text = (f"Ended. Winner: <@{result['winner']}>"
                        if result["winner"]
                        else "Cancelled — no entries.")
            else:
                raise ValueError("Unknown action.")
        except ValueError as exc:
            return await safe_edit_original(interaction, 
                embed=ui.error("Giveaway", str(exc)))
        await safe_edit_original(interaction, 
            embed=ui.success("Giveaway", text))


async def setup(bot):
    await bot.add_cog(Notifications(bot))
