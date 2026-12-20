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

    @discord.ui.button(label="Announcements", emoji="📢", row=2)
    async def announcements(self, interaction, button):
        view = discord.ui.View(timeout=300)
        view.add_item(AnnouncementChannelSelect())
        await interaction.response.send_message(
            "📢 **KAT Announcement Center**\n"
            "Select a channel in the root server, write the "
            "message, preview, then Send.",
            view=view, ephemeral=True)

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


class AnnouncementModal(discord.ui.Modal,
                        title="📢 Create Announcement"):
    ann_title = discord.ui.TextInput(
        label="Announcement title", max_length=200)
    content = discord.ui.TextInput(
        label="Message content",
        style=discord.TextStyle.paragraph, max_length=3500)
    style = discord.ui.TextInput(
        label="Style: STANDARD / IMPORTANT / EVENT / UPDATE",
        placeholder="STANDARD", required=False, max_length=32)
    image_style = discord.ui.TextInput(
        label="Image: NONE / BANNER / THUMBNAIL (optional)",
        placeholder="BANNER", required=False, max_length=32)
    banner = discord.ui.Label(
        text="Banner image (optional — text-only is fine)",
        component=discord.ui.FileUpload(
            required=False, max_values=1))

    def __init__(self, channel):
        super().__init__()
        self.channel = channel

    async def on_submit(self, interaction):
        if not ac.is_global_creator(interaction.user.id):
            return await interaction.response.send_message(
                "Access denied.", ephemeral=True)
        style = (str(self.style) or "STANDARD").upper()
        colours = {"IMPORTANT": ui.AMBER, "EVENT": ui.GOLD,
                   "UPDATE": ui.BLUE}
        embed = ui.embed(
            f"📢 {self.ann_title}",
            f"{self.content}\n\n— KAT Market Team",
            colours.get(style, ui.ROYAL_VIOLET))
        embed.set_author(name="KAT MARKET")
        image_file = None
        files = self.banner.component.values
        display = (str(self.image_style) or "BANNER").upper()
        if files and display != "NONE":
            attachment = files[0]
            data = await attachment.read()
            from kat_market.services.catalogue import validate_image
            try:
                ext, _mime = validate_image(
                    attachment.filename,
                    attachment.content_type or "", data)
            except ValueError as exc:
                return await interaction.response.send_message(
                    f"❌ {exc} Text-only announcements always "
                    "work — remove the image and retry.",
                    ephemeral=True)
            import io as _io
            image_file = discord.File(
                _io.BytesIO(data), filename=f"banner{ext}")
            if display == "THUMBNAIL":
                embed.set_thumbnail(url=f"attachment://banner{ext}")
            else:
                embed.set_image(url=f"attachment://banner{ext}")
        view = AnnouncementSendView(
            self.channel, embed, str(self.ann_title),
            str(self.content), style, image_file=image_file)
        await interaction.response.send_message(
            f"Preview for {self.channel.mention} — "
            "nothing sent yet:", embed=embed, view=view,
            ephemeral=True)


class AnnouncementSendView(discord.ui.View):
    def __init__(self, channel, embed, title, content, style,
                 image_file=None):
        super().__init__(timeout=600)
        self.channel = channel
        self.embed = embed
        self.title = title
        self.content = content
        self.style = style
        self.image_file = image_file
        self.sent = False

    @discord.ui.button(label="Send Now", emoji="🚀",
                       style=discord.ButtonStyle.success)
    async def send(self, interaction, button):
        if not ac.is_global_creator(interaction.user.id):
            return await interaction.response.send_message(
                "Access denied.", ephemeral=True)
        if self.sent:
            return await interaction.response.send_message(
                "Already sent — duplicate prevented.",
                ephemeral=True)
        perms = self.channel.permissions_for(
            self.channel.guild.me)
        if not perms.send_messages or not perms.embed_links:
            return await interaction.response.edit_message(
                content=f"❌ I cannot send embeds in "
                        f"{self.channel.mention}. Check my "
                        "permissions there.", view=None)
        message = await self.channel.send(
            embed=self.embed, file=self.image_file)
        self.sent = True
        async with get_pool().acquire() as conn:
            row = await conn.fetchrow(
                "INSERT INTO announcements (guild_id, "
                "creator_discord_id, channel_id, message_id, "
                "title, content, style, status, published_at) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7,'PUBLISHED',NOW()) "
                "RETURNING id",
                str(self.channel.guild.id),
                str(interaction.user.id),
                str(self.channel.id), str(message.id),
                self.title, self.content, self.style)
        await interaction.response.edit_message(
            content=f"✅ Published! Announcement "
                    f"KAT-ANN-{row['id']:06d} in "
                    f"{self.channel.mention}.", view=None)

    @discord.ui.button(label="Cancel", emoji="❌",
                       style=discord.ButtonStyle.danger)
    async def cancel(self, interaction, button):
        await interaction.response.edit_message(
            content="Cancelled — nothing sent.", view=None)


class AnnouncementChannelSelect(discord.ui.ChannelSelect):
    def __init__(self):
        super().__init__(
            placeholder="Select announcement channel",
            channel_types=[discord.ChannelType.text,
                           discord.ChannelType.news])

    async def callback(self, interaction):
        if not ac.is_global_creator(interaction.user.id):
            return await interaction.response.send_message(
                "Access denied.", ephemeral=True)
        channel = self.values[0]
        await interaction.response.send_modal(
            AnnouncementModal(channel))
