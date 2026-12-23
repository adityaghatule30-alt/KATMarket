"""Role panels (V57): /administration /realcash /katcontrol
/applyforbot /activatebot. Reuses partner/middleman systems.
Real-cash stays gated; panel shows status, moves no money.
"""
import os

import discord
from discord import app_commands
from discord.ext import commands

from kat_market import ui
from kat_market.database.connection import get_pool
from kat_market.services import partner_setup
from kat_market.services.access_control import (
    apply_for_server, decide_application, is_global_creator,
    is_main_guild, main_guild_id)
from kat_market.utils.interactions import safe_defer, safe_respond


def _is_server_admin(interaction) -> bool:
    guild, user = interaction.guild, interaction.user
    if guild is None:
        return False
    return (user.id == guild.owner_id
            or user.guild_permissions.administrator
            or user.guild_permissions.manage_guild)


def _is_kat_admin(interaction) -> bool:
    from kat_market.services.permissions import (
        check_admin, is_bot_owner)
    if is_bot_owner(interaction.user.id):
        return check_admin(interaction, "/katcontrol")
    if is_global_creator(interaction.user.id):
        return True
    role_id = os.getenv("KAT_ADMIN_ROLE_ID", "").strip()
    if role_id.isdigit() and interaction.guild:
        return any(r.id == int(role_id)
                   for r in interaction.user.roles)
    return any(r.name == "KAT Market Admin"
               for r in getattr(interaction.user, "roles", []))


class SectionView(discord.ui.View):
    def __init__(self, sections, details):
        super().__init__(timeout=900)
        self.details = details
        for name in sections[:20]:
            btn = discord.ui.Button(
                label=name[:80],
                style=discord.ButtonStyle.secondary)

            async def cb(interaction, name=name):
                await interaction.response.send_message(
                    self.details.get(name, name),
                    ephemeral=True)
            btn.callback = cb
            self.add_item(btn)


class ApplyModal(discord.ui.Modal,
                 title="Apply for KAT Market bot"):
    reason = discord.ui.TextInput(
        label="Reason for joining KAT", max_length=500)
    description = discord.ui.TextInput(
        label="Community description (optional)",
        required=False, max_length=500,
        style=discord.TextStyle.paragraph)

    async def on_submit(self, interaction):
        await safe_defer(interaction, ephemeral=True)
        guild = interaction.guild
        app = await apply_for_server(
            get_pool(), applicant_discord_id=interaction.user.id,
            applicant_username=str(interaction.user),
            guild_id=guild.id, guild_name=guild.name,
            description=str(self.description) or "-",
            purpose=str(self.reason),
            community_size=guild.member_count)
        posted = await _post_application(interaction, app)
        await safe_respond(
            interaction, embed=ui.success(
                "Application submitted 🐱",
                f"ID `{app['public_id']}` • {guild.name} "
                f"({guild.member_count} members)\n"
                + ("Sent to KAT admins for review."
                   if posted else
                   "Saved. KAT admins will review it.")))


class ReviewView(discord.ui.View):
    def __init__(self, application_id):
        super().__init__(timeout=7 * 24 * 3600)
        self.application_id = application_id

    async def _decide(self, interaction, approve):
        if not _is_kat_admin(interaction):
            return await interaction.response.send_message(
                "⛔ KAT admins only.", ephemeral=True)
        await safe_defer(interaction, ephemeral=True)
        try:
            status = await decide_application(
                get_pool(), application_id=self.application_id,
                approver_id=interaction.user.id,
                approve=approve)
        except Exception as exc:
            return await safe_respond(
                interaction, embed=ui.error("Cannot decide",
                                            str(exc)))
        note = ""
        if approve:
            app = await get_pool().fetchrow(
                "SELECT * FROM server_applications WHERE id=$1",
                self.application_id)
            code = await partner_setup.issue_activation_code(
                get_pool(), guild_id=app["guild_id"],
                application_id=self.application_id,
                actor_id=interaction.user.id,
                bound_user_id=app["applicant_discord_id"])
            try:
                user = await interaction.client.fetch_user(
                    int(app["applicant_discord_id"]))
                await user.send(
                    "🎉 KAT partnership approved!\nRun in your "
                    f"server: `/activatebot code:{code}`\n"
                    "Single-use, bound to you + your server, "
                    "expires in 24 hours.")
                note = " Code DM'd to applicant."
            except Exception:
                note = " ⚠️ DM failed; regenerate via KAT admins."
        await safe_respond(
            interaction, embed=ui.success(
                "Application decided",
                f"#{self.application_id}: {status}.{note}"))

    @discord.ui.button(label="Approve",
                       style=discord.ButtonStyle.success)
    async def approve_btn(self, interaction, button):
        await self._decide(interaction, True)

    @discord.ui.button(label="Reject",
                       style=discord.ButtonStyle.danger)
    async def reject_btn(self, interaction, button):
        await self._decide(interaction, False)

    @discord.ui.button(label="Request Information",
                       style=discord.ButtonStyle.secondary)
    async def info_btn(self, interaction, button):
        if not _is_kat_admin(interaction):
            return await interaction.response.send_message(
                "⛔ KAT admins only.", ephemeral=True)
        app = await get_pool().fetchrow(
            "SELECT * FROM server_applications WHERE id=$1",
            self.application_id)
        try:
            user = await interaction.client.fetch_user(
                int(app["applicant_discord_id"]))
            await user.send(
                "KAT admins need more information about your "
                f"application #{self.application_id}. Please "
                "reply to a KAT admin with details about your "
                "community.")
            msg = "Information requested via DM."
        except Exception:
            msg = "⚠️ Could not DM applicant."
        await interaction.response.send_message(
            msg, ephemeral=True)


async def _post_application(interaction, app) -> bool:
    root_id = main_guild_id()
    channel = None
    chan_id = os.getenv("KAT_APPLICATIONS_CHANNEL_ID", "")
    if chan_id.isdigit():
        channel = interaction.client.get_channel(int(chan_id))
    if channel is None and root_id.isdigit():
        root = interaction.client.get_guild(int(root_id))
        if root:
            channel = discord.utils.get(
                root.text_channels, name="📨・bot-applications")
    if channel is None:
        return False
    guild = interaction.guild
    embed = ui.card(
        "📨 Bot Application",
        description=f"**{guild.name}** (`{guild.id}`)\n"
                    f"Owner/applicant: {interaction.user} "
                    f"(`{interaction.user.id}`)\n"
                    f"Members: {guild.member_count}\n"
                    f"Application: `{app['public_id']}`")
    await channel.send(embed=embed,
                       view=ReviewView(app["id"]))
    return True


class RolePanels(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(
        name="administration",
        description="Partner server administration panel")
    @app_commands.guild_only()
    async def administration(self, interaction):
        await safe_defer(interaction, ephemeral=True)
        if not _is_server_admin(interaction):
            return await safe_respond(
                interaction, embed=ui.error(
                    "No access",
                    "Server owner / Manage Server only."))
        config = await partner_setup.get_config(
            get_pool(), guild_id=interaction.guild_id)
        if is_main_guild(interaction.guild_id):
            config = {"status": "ACTIVE"}
        if not config or config.get("status") != "ACTIVE":
            return await safe_respond(
                interaction, embed=ui.error(
                    "Not a partner server",
                    "Apply with `/applyforbot`, then activate "
                    "with `/activatebot`."))
        sections = [
            "Server Overview", "Member Management",
            "Member Verification", "Marketplace Moderation",
            "Reports and Disputes", "Channel Configuration",
            "Role Configuration", "Notifications",
            "Bot Settings", "Integration Status",
            "Rules Management",
            "Repair and Maintenance"]
        details = {
            "Server Overview":
                f"{interaction.guild.name} • "
                + ("MAIN KAT SERVER"
                   if is_main_guild(interaction.guild_id)
                   else "ACTIVE partner"),
            "Channel Configuration":
                "Use `.owner channels` / `.owner channels repair`",
            "Role Configuration":
                "Use `.owner roles` / `.owner roles repair`",
            "Notifications":
                "Use `.owner notifications on/off/channel`",
            "Bot Settings": "Use `.owner settings`",
            "Integration Status": "Use `.owner status`",
            "Repair and Maintenance":
                "Use `.owner repair` (confirmations built in)",
            "Marketplace Moderation":
                "Listing approvals appear in your review "
                "channels; KAT admin checks apply.",
            "Reports and Disputes":
                "Scam reports: `/kat` → Security.",
            "Member Management":
                "Use Discord roles; KAT Verified/Member roles "
                "are managed by `.owner roles`.",
            "Rules Management":
                "📚 View/Upload/Update/Re-index rules: "
                "bundled Grand Role Play rules auto-import "
                "per server on first question. Players ask "
                "via /kat → Help → Ask Server Rules. "
                "Re-index: re-upload updated file to repo "
                "docs/ and restart (hash dedupe).",
            "Member Verification":
                "Assign 💎・KAT VERIFIED after your checks.",
        }
        await safe_respond(
            interaction,
            embed=ui.card("🛠️ ADMINISTRATION Panel",
                          description="Partner server control."),
            view=SectionView(sections, details))

    @app_commands.command(
        name="realcash",
        description="Approved middleman panel")
    @app_commands.guild_only()
    async def realcash(self, interaction):
        await safe_defer(interaction, ephemeral=True)
        row = await get_pool().fetchrow(
            "SELECT * FROM middlemen WHERE guild_id=$1 AND "
            "discord_user_id=$2 AND is_suspended=FALSE",
            str(interaction.guild_id), str(interaction.user.id))
        if row is None and not is_global_creator(
                interaction.user.id):
            return await safe_respond(
                interaction, embed=ui.error(
                    "No access",
                    "Approved middlemen only. Apply via "
                    "`/kat` → Middleman."))
        counts = await get_pool().fetchrow(
            "SELECT COUNT(*) FILTER (WHERE status='OPEN') "
            "AS open_deals, COUNT(*) FILTER (WHERE "
            "middleman_discord_id=$1 AND status NOT IN "
            "('COMPLETED','CANCELLED')) AS active, "
            "COUNT(*) FILTER (WHERE middleman_discord_id=$1 "
            "AND status='COMPLETED') AS completed "
            "FROM deals WHERE guild_id=$2",
            str(interaction.user.id),
            str(interaction.guild_id))
        sections = [
            "Available Deals", "Active Deals",
            "Deposit Verification", "Buyer and Seller Details",
            "Deal Progress", "Payment Confirmation",
            "Dispute Handling", "Completed Deals",
            "Deal History"]
        gated = ("Real-cash fees/deposits stay gated until "
                 "owner + legal/payment review. No money is "
                 "moved by this panel.")
        details = {s: gated for s in sections}
        details["Available Deals"] = \
            f"Open deals here: {counts['open_deals']}"
        details["Active Deals"] = \
            f"Your active deals: {counts['active']}"
        details["Completed Deals"] = \
            f"Your completed deals: {counts['completed']}"
        await safe_respond(
            interaction,
            embed=ui.card("🤝 REALCASH Panel",
                          description=gated),
            view=SectionView(sections, details))

    @app_commands.command(
        name="katcontrol",
        description="Main KAT administrator panel")
    @app_commands.guild_only()
    async def katcontrol(self, interaction):
        await safe_defer(interaction, ephemeral=True)
        if not _is_kat_admin(interaction):
            return await safe_respond(
                interaction, embed=ui.error(
                    "No access", "KAT administrators only."))
        stats = await get_pool().fetchrow(
            "SELECT (SELECT COUNT(*) FROM server_applications "
            "WHERE status='PENDING') AS pending_apps, "
            "(SELECT COUNT(*) FROM partner_configurations "
            "WHERE status='ACTIVE') AS partners, "
            "(SELECT COUNT(*) FROM middlemen) AS middlemen, "
            "(SELECT COUNT(*) FROM news_items WHERE "
            "is_published=FALSE AND verification_status NOT "
            "IN ('REJECTED')) AS news_review")
        sections = [
            "Partner Applications", "Partner Server Management",
            "Middleman Management", "Game Intelligence",
            "News and Leak Review", "Vehicle Database",
            "State Prices", "Reports and Disputes",
            "Economy Management", "System Monitoring",
            "Bot Configuration", "Audit Logs"]
        details = {
            "Partner Applications":
                f"Pending: {stats['pending_apps']} — review "
                "in 📨・bot-applications or `/admin "
                "approve-application`.",
            "Partner Server Management":
                f"Active partners: {stats['partners']}",
            "Middleman Management":
                f"Approved middlemen: {stats['middlemen']}",
            "News and Leak Review":
                f"Awaiting review: {stats['news_review']}. "
                "Leaks never auto-publish.",
            "Game Intelligence":
                "Sources seeded unverified; enable only after "
                "identity check + API credentials.",
            "Vehicle Database":
                "Vehicles table ready; visual search needs "
                "Cloudflare AI config + reference images.",
            "State Prices":
                "Stored per vehicle; edit via admin workflow "
                "(Stage 2).",
            "Economy Management":
                "KAT Coins via `/kat`; money features gated.",
            "System Monitoring":
                "Storage: B2 primary. Check host console "
                "startup lines.",
            "Bot Configuration":
                "Env-only config; secrets never in Discord.",
            "Audit Logs": "Stored in Neon audit tables.",
            "Reports and Disputes":
                "Security Center via `/kat`.",
        }
        await safe_respond(
            interaction,
            embed=ui.card("👑 KAT CONTROL Panel",
                          description="Main KAT administration."),
            view=SectionView(sections, details))

    @app_commands.command(
        name="applyforbot",
        description="Apply to add KAT Market to your server")
    @app_commands.guild_only()
    async def applyforbot(self, interaction):
        if is_main_guild(interaction.guild_id):
            return await interaction.response.send_message(
                "👑 This is the MAIN KAT SERVER — no "
                "application or activation required.",
                ephemeral=True)
        if not _is_server_admin(interaction):
            return await interaction.response.send_message(
                "⛔ Server owner / Manage Server only.",
                ephemeral=True)
        await interaction.response.send_modal(ApplyModal())

    @app_commands.command(
        name="activatebot",
        description="Activate KAT Market with your code")
    @app_commands.guild_only()
    async def activatebot(self, interaction, code: str):
        await safe_defer(interaction, ephemeral=True)
        if is_main_guild(interaction.guild_id):
            return await safe_respond(
                interaction, embed=ui.success(
                    "MAIN KAT SERVER 👑",
                    "No activation required here."))
        if not _is_server_admin(interaction):
            return await safe_respond(
                interaction, embed=ui.error(
                    "No access",
                    "Server owner / Manage Server only."))
        try:
            await partner_setup.activate(
                get_pool(), guild_id=interaction.guild_id,
                code=code.strip(), actor_id=interaction.user.id,
                guild_name=interaction.guild.name)
        except ValueError as exc:
            return await safe_respond(
                interaction, embed=ui.error("Activation failed",
                                            str(exc)))
        note = ""
        try:
            from kat_market.services import partner_installer
            result = await partner_installer.install(
                get_pool(), guild=interaction.guild,
                actor_id=interaction.user.id)
            note = (f"\nSetup: {result.get('created', 0)} "
                    "created, "
                    f"{result.get('reused', 0)} reused.")
        except Exception as exc:
            note = (f"\n⚠️ Activated, but auto-setup needs "
                    f"attention ({type(exc).__name__}). "
                    "Run `.owner repair`.")
        await safe_respond(
            interaction, embed=ui.success(
                "KAT Market activated 🎉",
                "Partner server registered. "
                "`/administration` is now enabled." + note))


async def setup(bot):
    await bot.add_cog(RolePanels(bot))
