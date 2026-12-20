"""Hidden Global Creator dot commands + private DM panel (V31).

.owner/.status/.servers/.audit/.sync — prefix only, never in
slash picker. Root guild = KAT_ROOT_GUILD_ID or GUILD_ID env.
Every callback re-checks Global Creator authorisation.
"""

import os
import time

import discord
from discord.ext import commands

from kat_market import ui
from kat_market.database.connection import get_pool
from kat_market.services import access_control as ac
from kat_market.services import security_center
from kat_market.utils.interactions import safe_defer

SESSION_TTL = 900


def root_guild_id():
    raw = os.getenv("KAT_ROOT_GUILD_ID") or os.getenv("GUILD_ID")
    return int(raw) if raw and raw.isdigit() else None


class CreatorView(discord.ui.View):
    def __init__(self, owner_id):
        super().__init__(timeout=SESSION_TTL)
        self.owner_id = str(owner_id)
        self.created = time.time()

    async def interaction_check(self, interaction):
        if str(interaction.user.id) != self.owner_id or \
                not ac.is_global_creator(interaction.user.id) or \
                time.time() - self.created > SESSION_TTL:
            await interaction.response.send_message(
                "Access denied.", ephemeral=True)
            return False
        return True

    async def _show(self, interaction, title, body):
        await safe_defer(interaction, ephemeral=False)
        await interaction.edit_original_response(
            embed=ui.embed(title, body), view=CreatorView(
                self.owner_id))

    @discord.ui.button(label="Servers", emoji="🌐", row=0)
    async def servers(self, interaction, button):
        servers = await ac.list_servers(get_pool())
        lines = [f"• {s['guild_name']} (`{s['guild_id']}`) "
                 f"{s['status']} owner <@{s['owner_discord_id']}>"
                 for s in servers[:15]] or ["None registered."]
        await self._show(interaction, "🌐 Servers",
                         "\n".join(lines))

    @discord.ui.button(label="Applications", emoji="📨", row=0)
    async def applications(self, interaction, button):
        pending = await ac.pending_applications(get_pool())
        lines = [f"• KAT-APP-{a['id']:06d} {a['guild_name']} "
                 f"by <@{a['applicant_discord_id']}>"
                 for a in pending[:15]] or ["None pending."]
        lines.append("Approve via `/owner` dashboard.")
        await self._show(interaction, "📨 Applications",
                         "\n".join(lines))

    @discord.ui.button(label="Security", emoji="🛡️", row=0)
    async def security(self, interaction, button):
        counts = await security_center.dashboard_counts(get_pool())
        await self._show(
            interaction, "🛡️ Security Center",
            f"Open cases: {counts['open_cases']}\n"
            f"Confirmed: {counts['confirmed']}\n"
            f"Open alerts: {counts['open_alerts']}\n"
            f"Pending appeals: {counts['appeals']}")

    @discord.ui.button(label="System Health", emoji="💚", row=1)
    async def health(self, interaction, button):
        try:
            await get_pool().fetchval("SELECT 1")
            db = "✅ Database available"
        except Exception:
            db = "❌ Database unavailable"
        await self._show(interaction, "💚 System Health", db)

    @discord.ui.button(label="Audit Logs", emoji="📜", row=1)
    async def audit(self, interaction, button):
        try:
            rows = await get_pool().fetch(
                "SELECT action, actor_discord_id, created_at "
                "FROM security_audit ORDER BY created_at DESC "
                "LIMIT 10")
            lines = [f"• {r['action']} by "
                     f"{r['actor_discord_id']}" for r in rows]
        except Exception:
            lines = []
        await self._show(interaction, "📜 Audit Logs",
                         "\n".join(lines) or "No entries.")

    @discord.ui.button(label="Emergency", emoji="🚨", row=1)
    async def emergency(self, interaction, button):
        from kat_market.services import quality
        rows = await quality.emergency_status(get_pool())
        lines = [f"{'⏸️ PAUSED' if r['is_paused'] else '✅ ON'} "
                 f"{r['control_key']}" for r in rows]
        await self._show(
            interaction, "🚨 Emergency Controls",
            "\n".join(lines)
            + "\nPausing never deletes data or cancels "
              "verified deals.")

    @discord.ui.button(label="Home", emoji="🏠", row=1)
    async def home(self, interaction, button):
        await self._show(
            interaction, "👑 Global Creator Panel",
            "Private control panel. Session expires in "
            "15 minutes.")


class CreatorPanel(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def _authorised(self, ctx) -> bool:
        root = root_guild_id()
        ok = bool(ctx.guild and root
                  and ctx.guild.id == root
                  and ac.is_global_creator(ctx.author.id))
        try:
            await security_center.audit(
                get_pool(), actor_discord_id=ctx.author.id,
                guild_id=ctx.guild.id if ctx.guild else None,
                action="CREATOR_DOT_COMMAND",
                target_type="COMMAND",
                target_id=ctx.command.name if ctx.command else "?",
                new_state="ALLOWED" if ok else "DENIED")
        except Exception:
            pass
        return ok

    async def _panel(self, ctx):
        if not await self._authorised(ctx):
            return  # Silent: reveal nothing.
        try:
            await ctx.message.delete()
        except Exception:
            pass
        try:
            await ctx.author.send(
                embed=ui.embed(
                    "👑 Global Creator Panel",
                    "Private control panel. Session expires "
                    "in 15 minutes."),
                view=CreatorView(ctx.author.id))
        except discord.Forbidden:
            try:
                await ctx.send(
                    "I couldn't DM you — enable DMs from "
                    "server members.", delete_after=10)
            except Exception:
                pass

    @commands.command(name="owner", hidden=True)
    async def dot_owner(self, ctx):
        await self._panel(ctx)

    @commands.command(name="status", hidden=True)
    async def dot_status(self, ctx):
        await self._panel(ctx)

    @commands.command(name="servers", hidden=True)
    async def dot_servers(self, ctx):
        await self._panel(ctx)

    @commands.command(name="audit", hidden=True)
    async def dot_audit(self, ctx):
        await self._panel(ctx)

    @commands.command(name="sync", hidden=True)
    async def dot_sync(self, ctx):
        if not await self._authorised(ctx):
            return
        try:
            await ctx.message.delete()
        except Exception:
            pass
        synced = await self.bot.tree.sync()
        try:
            await ctx.author.send(
                f"✅ Synced {len(synced)} commands.")
        except Exception:
            pass


async def setup(bot):
    await bot.add_cog(CreatorPanel(bot))
