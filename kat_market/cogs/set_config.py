"""/set configuration dashboard (V20)."""

import discord
from discord import app_commands
from discord.ext import commands

from kat_market import ui
from kat_market.database.connection import get_pool
from kat_market.services import (
    central_admin, partner_installer, partner_setup)
from kat_market.services.multi_server import is_global_owner
from kat_market.utils.interactions import (
    KATView, safe_defer, safe_edit_original, safe_error)


def _is_admin(interaction):
    from kat_market.services.permissions import check_admin
    return check_admin(interaction, "/set")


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
        print(f"[KAT] channel select guild="
              f"{interaction.guild_id} channel={channel} "
              f"key={self.channel_key}")
        # Resolve + verify channel belongs to this guild.
        resolved = interaction.guild.get_channel(int(channel))
        if resolved is None:
            try:
                resolved = await interaction.client.fetch_channel(
                    int(channel))
            except Exception:
                resolved = None
            if resolved is not None:
                ch_guild = getattr(resolved, "guild_id", None)
                if ch_guild is None and getattr(
                        resolved, "guild", None) is not None:
                    ch_guild = resolved.guild.id
                print(f"[KAT] fetched channel guild={ch_guild}")
                if ch_guild is not None and \
                        ch_guild != interaction.guild_id:
                    resolved = None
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


SECTIONS = [
    ("🚗 Cars", "VEHICLE_LISTINGS"),
    ("👕 Skins", "SKIN_LISTINGS"),
    ("🏠 Houses", "PROPERTY_LISTINGS"),
    ("🏢 Businesses", "BUSINESS_LISTINGS"),
    ("📦 Other Items", "OTHER_LISTINGS"),
    ("🛟 Support", "SUPPORT_TICKETS"),
    ("🎉 Events", "EVENTS"),
    ("📢 Advertisements", "ADVERTISEMENT_PUBLICATION"),
    ("💎 Donations", "DONATION_ANNOUNCEMENTS"),
    ("🔐 Security", "SECURITY_REPORTS"),
    ("📣 Announcements", "ANNOUNCEMENTS"),
    ("🔔 Notifications", "NOTIFICATIONS"),
    ("📋 Information", "INFORMATION"),
    ("📜 Logs", "LOGS"),
    ("🛒 Buy Requests", "BUY_REQUESTS"),
    ("✅ Completed Deals", "COMPLETED_DEALS"),
]


class ChannelManagerView(KATView):
    def __init__(self):
        super().__init__(timeout=600)
        market = discord.ui.Select(
            placeholder="🛒 Marketplace channels",
            options=[discord.SelectOption(label=label,
                                          value=key)
                     for label, key in SECTIONS[:5]],
            row=0)
        market.callback = self._chosen
        self.add_item(market)
        community = discord.ui.Select(
            placeholder="💜 Community & KAT channels",
            options=[discord.SelectOption(label=label,
                                          value=key)
                     for label, key in SECTIONS[5:]],
            row=1)
        community.callback = self._chosen
        self.add_item(community)

    async def _chosen(self, interaction):
        await safe_defer(interaction, thinking=False)
        if not _is_admin(interaction):
            return await safe_error(
                interaction, embed=ui.error("Admins only"))
        key = interaction.data["values"][0]
        label = next(l for l, k in SECTIONS if k == key)
        current = (await central_admin.bindings(
            get_pool(), interaction.guild_id)).get(key)
        await safe_edit_original(
            interaction,
            embed=ui.embed(
                f"⚙️ {label} channel",
                f"Current: "
                f"{f'<#{current}>' if current else 'MISSING'}"
                "\nPick a channel from this server:"),
            view=ChannelSelectView(key, label))

    @discord.ui.button(label="Refresh", emoji="🔄", row=2)
    async def refresh(self, interaction, button):
        await safe_defer(interaction, thinking=False)
        await safe_edit_original(
            interaction, embed=manager_embed(),
            view=ChannelManagerView())

    @discord.ui.button(label="View All Mappings",
                       emoji="📋", row=2)
    async def mappings(self, interaction, button):
        await safe_defer(interaction, thinking=False)
        current = await central_admin.bindings(
            get_pool(), interaction.guild_id)
        lines = [
            f"{label}: "
            f"{f'<#{current[key]}>' if current.get(key) else 'MISSING'}"
            for label, key in SECTIONS]
        await safe_edit_original(
            interaction,
            embed=ui.embed("📋 Channel Mappings",
                           "\n".join(lines)),
            view=ChannelManagerView())

    @discord.ui.button(label="Repair Channels",
                       emoji="🛠️", row=3)
    async def repair(self, interaction, button):
        await safe_defer(interaction, thinking=True)
        from kat_market.services import market_setup
        try:
            result = await market_setup.run_setup(
                get_pool(), guild=interaction.guild,
                actor_id=interaction.user.id)
            text = (f"Created {len(result['created'])}, "
                    f"reused {len(result['reused'])}, "
                    f"mappings {result.get('mapped', 0)}.")
        except Exception as exc:
            text = f"Repair failed: {exc}"
        await safe_edit_original(
            interaction,
            embed=ui.embed("🛠️ Repair Channels", text),
            view=ChannelManagerView())

    @discord.ui.button(label="Back to Administration",
                       emoji="🏠", row=3)
    async def back(self, interaction, button):
        await safe_defer(interaction, thinking=False)
        await safe_edit_original(
            interaction,
            embed=ui.embed(
                "🏠 Administration",
                "Use `/administration` for the full panel."),
            view=None)


def manager_embed():
    return ui.embed(
        "⚙️ KAT CHANNEL MANAGER",
        "Configure where KAT features and marketplace "
        "listings appear in your server.\n"
        "Admin review stays on the main KAT server.")


INSTALL_STEPS = [
    "Activation verified", "Server identified",
    "Owner identified", "Creating category",
    "Creating channels", "Creating roles",
    "Configuring permissions", "Saving configuration"]


async def run_installer(interaction):
    """Progress embed + one-click install/repair (V49)."""
    done = []

    def progress_embed(final=None):
        lines = [
            f"- [{'x' if step in done else ' '}] {step}"
            for step in INSTALL_STEPS]
        if final:
            lines.append("\n" + final)
        return ui.embed("🐈 KAT MARKET INSTALLER",
                        "\n".join(lines))

    await safe_edit_original(
        interaction, embed=progress_embed(),
        view=PartnerSetupView())

    async def progress(step, ok=True):
        if step not in done:
            done.append(step)
        await safe_edit_original(
            interaction, embed=progress_embed(),
            view=PartnerSetupView())

    try:
        result = await partner_installer.install(
            get_pool(), guild=interaction.guild,
            actor_id=interaction.user.id, progress=progress)
    except PermissionError as exc:
        return await safe_edit_original(
            interaction,
            embed=ui.error("Missing bot permissions", str(exc)),
            view=PartnerSetupView())
    except ValueError as exc:
        return await safe_edit_original(
            interaction, embed=ui.error("Installer", str(exc)),
            view=PartnerSetupView())
    final = (
        f"✅ **Ready! Setup {result['completion']}%**\n"
        + ("Created: " + ", ".join(result["created"]) + "\n"
           if result["created"] else "")
        + ("Reused existing: " + ", ".join(result["reused"])
           if result["reused"] else ""))
    await safe_edit_original(
        interaction, embed=progress_embed(final),
        view=PartnerSetupView())


class PartnerSetupView(KATView):
    """Partner setup dashboard with AUTO SETUP (V48)."""

    def __init__(self):
        super().__init__(timeout=600)

    @discord.ui.button(label="AUTO SETUP / REPAIR", emoji="⚙️",
                       style=discord.ButtonStyle.success)
    async def auto_setup(self, interaction, button):
        await safe_defer(interaction, ephemeral=True)
        if not _is_admin(interaction):
            return await safe_error(
                interaction, embed=ui.error("Admins only"))
        await run_installer(interaction)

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
    bar = "▰" * (pct // 10) + "▱" * (10 - pct // 10)
    return ui.card(
        "🤝 Partner Dashboard",
        "Tap ⚙️ AUTO SETUP / REPAIR to create or restore "
        "recommended channels and roles.",
        fields=[
            ("Server", f"**{interaction.guild.name}**", True),
            ("Server ID", f"`{interaction.guild_id}`", True),
            ("Status", ui.status_indicator(config["status"]),
             True),
            ("Setup", f"{bar} **{pct}%**", False),
            ("Activated",
             str(config.get("activated_at") or "—"), True)])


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
                   description="Open KAT Channel Manager")
    @app_commands.guild_only()
    async def channels(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._guard(interaction):
            return
        await safe_edit_original(
            interaction, embed=manager_embed(),
            view=ChannelManagerView())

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
                code=code, actor_id=interaction.user.id,
                guild_name=interaction.guild.name)
        except ValueError as exc:
            return await safe_edit_original(
                interaction,
                embed=ui.error("Activation failed", str(exc)))
        await run_installer(interaction)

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


    @group.command(name="partner-repair",
                   description="Repair missing partner resources")
    @app_commands.guild_only()
    async def partner_repair(self, interaction):
        await safe_defer(interaction, ephemeral=True)
        if not await self._guard(interaction):
            return
        config = await partner_setup.get_config(
            get_pool(), guild_id=interaction.guild_id)
        if not config or config["status"] != "ACTIVE":
            return await safe_edit_original(
                interaction, embed=ui.error(
                    "Not activated",
                    "Activate first: `/set partner-activate "
                    "code:<code>`."))
        await run_installer(interaction)


async def setup(bot):
    await bot.add_cog(SetConfig(bot))
