"""Partner network + Staff Center commands (Milestone G)."""

import logging
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks

from kat_market.database.connection import get_pool
from kat_market.services import partner_staff as service
from kat_market.services.staff_permissions import (
    PERMISSIONS,
    configure_role_permission,
    has_permission,
    set_member_override,
)
from kat_market.utils.interactions import (
    safe_defer)

logger = logging.getLogger("kat_market.partner_staff_cog")


class PartnerStaff(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        if not self._delivery_loop.is_running():
            self._delivery_loop.start()

    async def cog_unload(self):
        self._delivery_loop.cancel()

    @tasks.loop(minutes=2)
    async def _delivery_loop(self):
        """Deliver queued public partner feeds (deduped)."""
        try:
            deliveries = await service.pending_deliveries(get_pool())
        except Exception:
            logger.exception("[KAT] Partner delivery loop failed.")
            return
        for delivery in deliveries:
            try:
                channel = self.bot.get_channel(
                    int(delivery["announcement_channel_id"]))
                if channel is None:
                    channel = await self.bot.fetch_channel(
                        int(delivery["announcement_channel_id"]))
                await channel.send(
                    f"📣 **KAT {delivery['feed_category'].replace('_', ' ').title()}** "
                    f"— {delivery['source_type']} "
                    f"#{delivery['source_id']} is now public on "
                    "KAT Market (Server 2).")
                await service.mark_delivery(
                    get_pool(), delivery_id=delivery["id"],
                    delivered=True)
            except Exception:
                logger.warning(
                    "Partner delivery %s failed.", delivery["id"])
                await service.mark_delivery(
                    get_pool(), delivery_id=delivery["id"],
                    delivered=False)

    @_delivery_loop.before_loop
    async def _before_delivery(self):
        await self.bot.wait_until_ready()

    async def _is_staff(self, interaction, permission="STAFF_MANAGE") -> bool:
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

    partner = app_commands.Group(
        name="kat-partner", description="KAT Partner Network.")
    staff = app_commands.Group(
        name="admin", description="KAT Market administration.")

    @partner.command(
        name="setup",
        description="Set up partner announcement feeds (admin).")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def partner_setup(
        self, interaction: discord.Interaction,
        channel: discord.TextChannel, categories: str,
        enabled: bool = True,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        chosen = [c.strip().upper() for c in categories.split(",")
                  if c.strip()]
        try:
            row = await service.partner_setup(
                get_pool(), guild_id=interaction.guild_id,
                channel_id=channel.id, categories=chosen,
                actor_discord_id=interaction.user.id, enabled=enabled)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error} Options: "
                + ", ".join(service.FEED_CATEGORIES),
                ephemeral=True)
            return
        await interaction.followup.send(
            f"🤝 Partner feeds {'enabled' if enabled else 'disabled'} "
            f"in {channel.mention}: {', '.join(chosen)}. "
            + ("Verified ✅" if row["is_verified"] else
               "Awaiting KAT staff verification before delivery."),
            ephemeral=True)

    @partner.command(
        name="status", description="Partner feed status.")
    @app_commands.guild_only()
    async def partner_status(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        row = await service.partner_status(
            get_pool(), guild_id=interaction.guild_id)
        if row is None:
            await interaction.followup.send(
                "Not set up. An admin can run `/kat-partner setup`.",
                ephemeral=True)
            return
        await interaction.followup.send(
            f"Feeds enabled: {row['feeds_enabled']} · "
            f"Verified: {row['is_verified']} · "
            f"Categories: {row['feed_categories']}",
            ephemeral=True)








    # V47: five-command mode removes /middleman and /security,
    # so their staff actions live under /staff, delegating to
    # the original cog callbacks (same services, permission
    # keys, registry and alert behaviour — no drift).





    @staff.command(
        name="leave-all-servers",
        description="Bot owner: bot leaves ALL servers.")
    @app_commands.guild_only()
    async def leave_all_servers(self, interaction,
                                confirm: bool = False):
        await safe_defer(interaction, ephemeral=True)
        from kat_market.services.permissions import is_bot_owner
        if not is_bot_owner(interaction.user.id):
            return await interaction.followup.send(
                "⛔ Bot owner only.", ephemeral=True)
        guilds = list(interaction.client.guilds)
        if not confirm:
            names = "\n".join(
                f"• {g.name} (`{g.id}`)" for g in guilds)
            return await interaction.followup.send(
                f"Bot is in {len(guilds)} server(s):\n{names}\n"
                "Run again with `confirm:True` to leave ALL. "
                "Database data is NOT deleted.",
                ephemeral=True)
        left = []
        for guild in guilds:
            try:
                await guild.leave()
                left.append(guild.name)
            except Exception:
                pass
        try:
            await interaction.user.send(
                f"👋 Bot left {len(left)} server(s): "
                + ", ".join(left))
        except Exception:
            pass

    @staff.command(
        name="reset-applications",
        description="Bot owner: reset ALL applications.")
    @app_commands.guild_only()
    async def reset_applications(self, interaction,
                                 confirm: bool = False):
        await safe_defer(interaction, ephemeral=True)
        from kat_market.services.permissions import is_bot_owner
        if not is_bot_owner(interaction.user.id):
            return await interaction.followup.send(
                "⛔ Bot owner only.", ephemeral=True)
        if not confirm:
            return await interaction.followup.send(
                "⚠️ This deletes ALL server applications + "
                "activation codes and sets partners back to "
                "PENDING_ACTIVATION. Listings/users untouched. "
                "Run again with `confirm:True`.",
                ephemeral=True)
        from kat_market.services import partner_setup
        counts = await partner_setup.reset_all_applications(
            get_pool())
        await interaction.followup.send(
            f"🧹 Applications reset: {counts}. "
            "Servers can apply fresh with /applyforbot.",
            ephemeral=True)

    @staff.command(
        name="redeem",
        description="Redeem single-use admin invitation code.")
    @app_commands.guild_only()
    async def admin_redeem(self, interaction, code: str):
        await safe_defer(interaction, ephemeral=True)
        from kat_market.services import admin_redeem as ar
        import os as _os
        try:
            await ar.redeem(
                get_pool(), code=code,
                user_id=interaction.user.id,
                guild_id=interaction.guild_id)
        except (PermissionError, ValueError) as exc:
            return await interaction.followup.send(
                f"⛔ {exc}", ephemeral=True)
        guild = interaction.guild
        role = None
        configured = _os.getenv("KAT_ADMIN_ROLE_ID", "").strip()
        if configured.isdigit():
            role = guild.get_role(int(configured))
        if role is None:
            role = discord.utils.get(
                guild.roles, name="KAT Market Admin")
        if role is None:
            if not guild.me.guild_permissions.manage_roles:
                return await interaction.followup.send(
                    "✅ Code redeemed, but bot lacks Manage "
                    "Roles to assign the admin role. Grant it, "
                    "then ask owner to re-issue.", ephemeral=True)
            role = await guild.create_role(
                name="KAT Market Admin",
                permissions=discord.Permissions.none(),
                reason="KAT admin invitation redemption")
        member = guild.get_member(interaction.user.id)
        if member is not None and role not in member.roles:
            await member.add_roles(
                role, reason="KAT admin invitation redemption")
        await interaction.followup.send(
            f"✅ Admin invitation redeemed. {role.mention} "
            "assigned (no Administrator permission granted).",
            ephemeral=True)

    @staff.command(
        name="revoke",
        description="Owner: revoke unredeemed admin invitation.")
    @app_commands.guild_only()
    async def admin_revoke(self, interaction):
        await safe_defer(interaction, ephemeral=True)
        from kat_market.services import admin_redeem as ar
        try:
            await ar.revoke(
                get_pool(), actor_id=interaction.user.id)
        except PermissionError as exc:
            return await interaction.followup.send(
                f"⛔ {exc}", ephemeral=True)
        await interaction.followup.send(
            "✅ Unredeemed admin invitation revoked.",
            ephemeral=True)


    @staff.command(
        name="approve-application",
        description="Admin: approve/reject partner application.")
    @app_commands.guild_only()
    async def approve_application(
            self, interaction, application_id: int,
            approve: bool = True):
        await safe_defer(interaction, ephemeral=True)
        from kat_market.services import access_control as ac
        from kat_market.services import partner_setup
        try:
            status = await ac.decide_application(
                get_pool(), application_id=application_id,
                approver_id=interaction.user.id, approve=approve)
        except (PermissionError, ValueError) as exc:
            return await interaction.followup.send(
                f"⛔ {exc}", ephemeral=True)
        note = ""
        if approve:
            app = await get_pool().fetchrow(
                "SELECT * FROM server_applications WHERE id=$1",
                application_id)
            if app:
                code = await partner_setup.issue_activation_code(
                    get_pool(), guild_id=app["guild_id"],
                    application_id=application_id,
                    actor_id=interaction.user.id)
                try:
                    user = await interaction.client.fetch_user(
                        int(app["applicant_discord_id"]))
                    await user.send(
                        "🎉 Your KAT Market partnership was "
                        "approved!\nActivation code: "
                        f"`{code}`\nRun in your server: "
                        "`/set partner-activate code:" + code +
                        "`\nSingle-use, expires in 24 hours.")
                    note = " Activation code DM'd to applicant."
                except Exception:
                    note = (" Could not DM applicant; code "
                            f"(share privately): `{code}`")
        await interaction.followup.send(
            f"✅ KAT-APP-{application_id:06d}: {status}.{note}",
            ephemeral=True)


async def setup(bot):
    await bot.add_cog(PartnerStaff(bot))
