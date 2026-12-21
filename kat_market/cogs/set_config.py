"""/set configuration dashboard (V20)."""

import discord
from discord import app_commands
from discord.ext import commands

from kat_market import ui
from kat_market.database.connection import get_pool
from kat_market.services import central_admin, partner_setup
from kat_market.services.multi_server import is_global_owner
from kat_market.utils.interactions import (
    KATView, safe_defer, safe_edit_original, safe_error)


def _is_admin(interaction):
    return interaction.user.guild_permissions.administrator


class ChannelSelectView(KATView):
    """Channel picker limited to the current guild by Discord."""

    def __init__(self, channel_key, label):
        super().__init__(timeout=300)
        self.channel_key = channel_key
        self.label = label
        select = discord.ui.ChannelSelect(
            placeholder=f"Select channel for {label}",
            channel_types=[discord.ChannelType.text],
            min_values=1, max_values=1)
        select.callback = self._selected
        self.add_item(select)

    async def _selected(self, interaction):
        # Plain defer: success edits this picker message; errors go
        # out as ephemeral follow-ups (safe_error handles that).
        await safe_defer(interaction, thinking=False)
        if not _is_admin(interaction):
            return await safe_error(
                interaction, embed=ui.error("Admins only"))
        channel = interaction.data["values"][0]
        # Resolve + verify channel belongs to this guild.
        resolved = interaction.guild.get_channel(int(channel))
        if resolved is None:
            return await safe_error(
                interaction, embed=ui.error(
                    "Channel not in this server",
                    "Pick a channel from this guild."))
        perms = resolved.permissions_for(interaction.guild.me)
        await central_admin.set_binding(
            get_pool(), guild_id=interaction.guild_id,
            channel_key=self.channel_key, channel_id=resolved.id,
            actor_discord_id=interaction.user.id)
        warning = "" if (perms.send_messages and perms.embed_links) \
            else "\n⚠️ Bot lacks Send/Embed permission there."
        await safe_edit_original(
            interaction, embed=ui.success(
                f"{self.label} → {resolved.mention}",
                "Saved." + warning), view=None)


class PartnerSetupView(KATView):
    """Partner setup dashboard with AUTO SETUP (V48)."""

    def __init__(self):
        super().__init__(timeout=600)

    @discord.ui.button(label="AUTO SETUP", emoji="⚙️",
                       style=discord.ButtonStyle.success)
    async def auto_setup(self, interaction, button):
        await safe_defer(interaction, ephemeral=True)
        if not _is_admin(interaction):
            return await safe_error(
                interaction, embed=ui.error("Admins only"))
        guild = interaction.guild
        me = guild.me
        if not (me.guild_permissions.manage_channels
                and me.guild_permissions.manage_roles):
            return await safe_edit_original(
                interaction, embed=ui.error(
                    "Missing bot permissions",
                    "Give KAT **Manage Channels** and "
                    "**Manage Roles**, then tap AUTO SETUP "
                    "again. Nothing was changed."))
        wanted_channels = {
            "announcements": "kat-announcements",
            "notifications": "kat-notifications",
            "logs": "kat-partner-logs",
            "verification": "kat-verification"}
        wanted_roles = {
            "owner": "KAT Partner Owner",
            "administrator": "KAT Partner Admin",
            "moderator": "KAT Partner Moderator",
            "verified": "KAT Verified",
            "notification": "KAT Notifications"}
        channels, roles, created = {}, {}, []
        for key, name in wanted_channels.items():
            existing = discord.utils.get(
                guild.text_channels, name=name)
            channel = existing or await guild.create_text_channel(
                name, reason="KAT Partner auto setup")
            if not existing:
                created.append(f"#{name}")
            channels[key] = str(channel.id)
        for key, name in wanted_roles.items():
            existing = discord.utils.get(guild.roles, name=name)
            role = existing or await guild.create_role(
                name=name, reason="KAT Partner auto setup")
            if not existing:
                created.append(f"@{name}")
            roles[key] = str(role.id)
        try:
            config = await partner_setup.save_setup(
                get_pool(), guild_id=interaction.guild_id,
                actor_id=interaction.user.id,
                channels=channels, roles=roles)
        except ValueError as exc:
            return await safe_edit_original(
                interaction, embed=ui.error("Auto setup", str(exc)))
        pct = partner_setup.completion_percent(config)
        await safe_edit_original(
            interaction, embed=ui.success(
                "⚙️ Partner Auto Setup complete",
                f"Setup: **{pct}%**\n"
                + ("Created: " + ", ".join(created)
                   if created else
                   "Reused existing channels/roles — "
                   "nothing overwritten.")),
            view=PartnerSetupView())

    @discord.ui.button(label="Refresh", emoji="🔄")
    async def refresh(self, interaction, button):
        await safe_defer(interaction, ephemeral=True)
        config = await partner_setup.get_config(
            get_pool(), guild_id=interaction.guild_id)
        await safe_edit_original(
            interaction,
            embed=_partner_embed(interaction, config),
            view=PartnerSetupView())


def _partner_embed(interaction, config):
    if not config:
        return ui.info(
            "🤝 Partner Server",
            "Not activated. Apply via `/kat` → Help → "
            "Apply for Server, get approved, then run "
            "`/set partner-activate code:<code>`.")
    pct = partner_setup.completion_percent(config)
    return ui.embed(
        "🤝 Partner Dashboard",
        f"Server: **{interaction.guild.name}** "
        f"(`{interaction.guild_id}`)\n"
        f"Status: **{config['status']}**\n"
        f"Setup completion: **{pct}%**\n"
        f"Activated: {config.get('activated_at') or '—'}\n"
        "Tap ⚙️ AUTO SETUP to create/reuse recommended "
        "channels and roles.")


class SetConfig(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    group = app_commands.Group(
        name="set", description="KAT Market configuration")

    async def _guard(self, interaction):
        if not _is_admin(interaction):
            await safe_error(
                interaction, embed=ui.error("Admins only"))
            return False
        return True

    @group.command(name="dashboard",
                   description="Configuration dashboard")
    @app_commands.guild_only()
    async def dashboard(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._guard(interaction):
            return
        status = await central_admin.config_status(
            get_pool(), guild_id=interaction.guild_id)
        embed = ui.embed(
            "⚙️ KAT Configuration",
            f"Guild: **{interaction.guild.name}** "
            f"(`{interaction.guild_id}`)\n"
            f"Central Admin Server: "
            f"`{status['central_admin_guild'] or 'not set'}`"
            f"{' (this server)' if status['is_central_admin'] else ''}\n"
            "Use `/set channels`, `/set status`, "
            "`/set admin-review`, `/set test`.")
        await safe_edit_original(interaction, 
            embed=embed)

    @group.command(name="channels",
                   description="Configure a channel for a section")
    @app_commands.guild_only()
    @app_commands.describe(
        section="CARS, SKINS, HOUSES, BUSINESSES, OTHER, "
                "SUPPORT, EVENTS, ADVERTISEMENTS, DONATIONS, "
                "SECURITY, PARTNER, NOTIFICATIONS")
    async def channels(self, interaction, section: str):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._guard(interaction):
            return
        mapping = {**central_admin.MARKETPLACE_CHANNELS,
                   **central_admin.COMMUNITY_CHANNELS}
        key = mapping.get(section.upper())
        if not key:
            return await safe_edit_original(interaction, 
                embed=ui.error(
                    "Unknown section",
                    "Choose: " + ", ".join(mapping)))
        current = (await central_admin.bindings(
            get_pool(), interaction.guild_id)).get(key)
        await safe_edit_original(interaction, 
            embed=ui.embed(
                f"⚙️ {section.upper()} channel",
                f"Current: {f'<#{current}>' if current else 'MISSING'}"
                "\nPick a text channel from this server:"),
            view=ChannelSelectView(key, section.upper()))

    @group.command(
        name="admin-server",
        description="Global owner: set central Admin Server")
    @app_commands.guild_only()
    async def admin_server(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        pool = get_pool()
        if not await is_global_owner(pool, interaction.user.id):
            return await safe_edit_original(interaction, 
                embed=ui.error(
                    "Global KAT owner only",
                    "Partner admins cannot change the central "
                    "Admin Server."))
        await central_admin.set_admin_guild(
            pool, guild_id=interaction.guild_id,
            actor_discord_id=interaction.user.id)
        await safe_edit_original(interaction, 
            embed=ui.success(
                "Central Admin Server set",
                f"**{interaction.guild.name}** is now the "
                "central moderation hub. Configure review "
                "channels with `/set admin-review`."))

    @group.command(
        name="admin-review",
        description="Configure central review channel")
    @app_commands.guild_only()
    @app_commands.describe(
        section="MAIN, CARS, SKINS, PROPERTIES, BUSINESSES, "
                "OTHER, SECURITY, ESCALATION, ADMIN_NOTIFICATIONS")
    async def admin_review(self, interaction, section: str = "MAIN"):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        pool = get_pool()
        admin_guild = await central_admin.get_admin_guild(pool)
        if admin_guild != interaction.guild_id:
            return await safe_edit_original(interaction, 
                embed=ui.error(
                    "Central Admin Server only",
                    "Review channels can only be configured "
                    "inside the designated Admin Server."))
        if not await self._guard(interaction):
            return
        key = central_admin.REVIEW_CHANNELS.get(section.upper())
        if not key:
            return await safe_edit_original(interaction, 
                embed=ui.error("Unknown review section"))
        await safe_edit_original(interaction, 
            embed=ui.embed(
                f"🛡️ Review channel: {section.upper()}",
                "Pick a private staff text channel:"),
            view=ChannelSelectView(key, f"Review {section.upper()}"))

    @group.command(name="status",
                   description="Configuration status summary")
    @app_commands.guild_only()
    async def status(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._guard(interaction):
            return
        status = await central_admin.config_status(
            get_pool(), guild_id=interaction.guild_id)
        lines = [
            f"{'✅' if v == 'CONFIGURED' else '❌'} {k}: {v}"
            for k, v in status["channels"].items()]
        embed = ui.embed(
            "⚙️ Configuration Status",
            f"Central Admin: `{status['central_admin_guild'] or 'MISSING'}`\n"
            f"Review routing: "
            f"{'CONFIGURED' if status['review_routing'] else 'MISSING'}\n\n"
            + "\n".join(lines))
        await safe_edit_original(interaction, 
            embed=embed)

    @group.command(name="test",
                   description="Test configured channels")
    @app_commands.guild_only()
    async def test(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._guard(interaction):
            return
        bindings = await central_admin.bindings(
            get_pool(), interaction.guild_id)
        lines = []
        for key, channel_id in sorted(bindings.items()):
            channel = interaction.guild.get_channel(
                int(channel_id))
            if channel is None:
                lines.append(f"❌ {key}: INVALID (channel gone)")
                continue
            perms = channel.permissions_for(interaction.guild.me)
            ok = perms.send_messages and perms.embed_links
            lines.append(
                f"{'✅' if ok else '⚠️'} {key}: {channel.mention} "
                f"{'CONFIGURED' if ok else 'PERMISSION_ERROR'}")
        await safe_edit_original(interaction, 
            embed=ui.embed("🧪 Channel Test",
                           "\n".join(lines) or "Nothing configured."))

    @group.command(name="reset",
                   description="Clear a channel binding")
    @app_commands.guild_only()
    async def reset(self, interaction, section: str):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._guard(interaction):
            return
        mapping = {**central_admin.MARKETPLACE_CHANNELS,
                   **central_admin.COMMUNITY_CHANNELS,
                   **central_admin.REVIEW_CHANNELS}
        key = mapping.get(section.upper())
        if not key:
            return await safe_edit_original(interaction, 
                embed=ui.error("Unknown section"))
        await central_admin.clear_binding(
            get_pool(), guild_id=interaction.guild_id,
            channel_key=key,
            actor_discord_id=interaction.user.id)
        await safe_edit_original(interaction, 
            embed=ui.success(f"{section.upper()} cleared"))

    @group.command(name="partner-activate",
                   description="Activate partner system with code")
    @app_commands.guild_only()
    async def partner_activate(self, interaction, code: str):
        await safe_defer(interaction, ephemeral=True)
        if not await self._guard(interaction):
            return
        try:
            await partner_setup.activate(
                get_pool(), guild_id=interaction.guild_id,
                code=code, actor_id=interaction.user.id)
        except ValueError as exc:
            return await safe_edit_original(
                interaction,
                embed=ui.error("Activation failed", str(exc)))
        config = await partner_setup.get_config(
            get_pool(), guild_id=interaction.guild_id)
        await safe_edit_original(
            interaction,
            embed=ui.success(
                "🤝 Partner activated!",
                "Now open `/set partner-setup` and tap "
                "⚙️ AUTO SETUP."),
            view=PartnerSetupView())

    @group.command(name="partner-setup",
                   description="Partner setup dashboard")
    @app_commands.guild_only()
    async def partner_setup_cmd(self, interaction):
        await safe_defer(interaction, ephemeral=True)
        if not await self._guard(interaction):
            return
        config = await partner_setup.get_config(
            get_pool(), guild_id=interaction.guild_id)
        await safe_edit_original(
            interaction,
            embed=_partner_embed(interaction, config),
            view=PartnerSetupView())

    @group.command(name="partner-dashboard",
                   description="Partner status dashboard")
    @app_commands.guild_only()
    async def partner_dashboard(self, interaction):
        await safe_defer(interaction, ephemeral=True)
        config = await partner_setup.get_config(
            get_pool(), guild_id=interaction.guild_id)
        await safe_edit_original(
            interaction,
            embed=_partner_embed(interaction, config),
            view=PartnerSetupView())

    @group.command(name="partner-status",
                   description="Partner partnership status")
    @app_commands.guild_only()
    async def partner_status_cmd(self, interaction):
        await safe_defer(interaction, ephemeral=True)
        config = await partner_setup.get_config(
            get_pool(), guild_id=interaction.guild_id)
        await safe_edit_original(
            interaction,
            embed=_partner_embed(interaction, config),
            view=PartnerSetupView())

    @group.command(name="partner-disable",
                   description="Disable partnership (admin)")
    @app_commands.guild_only()
    async def partner_disable(self, interaction):
        await safe_defer(interaction, ephemeral=True)
        if not await self._guard(interaction):
            return
        try:
            await partner_setup.set_status(
                get_pool(), guild_id=interaction.guild_id,
                actor_id=interaction.user.id, status="DISABLED")
        except ValueError as exc:
            return await safe_edit_original(
                interaction, embed=ui.error("Disable", str(exc)))
        await safe_edit_original(
            interaction, embed=ui.info(
                "Partnership disabled",
                "Configuration and history are preserved. "
                "KAT admins can re-enable it."))


async def setup(bot):
    await bot.add_cog(SetConfig(bot))
