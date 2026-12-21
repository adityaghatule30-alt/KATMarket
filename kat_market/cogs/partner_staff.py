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
        name="staff", description="KAT Staff Control Center.")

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

    @staff.command(
        name="analytics", description="Staff: KAT analytics summary.")
    @app_commands.guild_only()
    async def analytics(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(
                interaction, "COMMUNITY_ANALYTICS"):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        summary = await service.analytics_summary(
            get_pool(), guild_id=interaction.guild_id)
        lines = [
            f"🚗 Vehicle listings: {summary['vehicle_listings_total']} "
            f"(active {summary['vehicle_listings_active']})",
            f"🛒 Marketplace listings: "
            f"{summary['marketplace_listings_total']} "
            f"{summary['listings_by_category']}",
            f"⏳ Pending review: {summary['pending_listings']}",
            f"✅ Verified sales: {summary['verified_sales']} "
            f"(avg {summary['verified_avg_sold_price']})",
            f"🛡️ Scam reports: {summary['scam_reports']} "
            f"(confirmed {summary['confirmed_scammers']})",
            f"🤝 Deals active/completed: {summary['active_deals']}/"
            f"{summary['completed_deals']}",
            f"🪙 Coin circulation: {summary['coin_circulation']:,}",
            f"🎉 Event registrations: "
            f"{summary['event_registrations']}",
            f"⚠️ Failed Discord actions: "
            f"{summary['failed_discord_actions']}",
            f"🤝 Verified partners: {summary['partners_verified']}",
            f"🔥 Popular vehicles: {summary['popular_vehicles']}",
        ]
        embed = discord.Embed(
            title="📊 KAT Analytics",
            description="\n".join(lines),
            color=discord.Color.blue())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @staff.command(
        name="audit", description="Staff: search audit logs.")
    @app_commands.guild_only()
    async def audit(
        self, interaction: discord.Interaction, query: str = ""
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        rows = await service.audit_search(
            get_pool(), guild_id=interaction.guild_id, query=query)
        lines = [
            f"`{r['action_key']}` by {r['actor_discord_id']} → "
            f"{r.get('target_type')} {r.get('target_id')} "
            f"({str(r['created_at'])[:16]})"
            for r in rows
        ]
        embed = discord.Embed(
            title="🧾 Audit Logs",
            description="\n".join(lines) or "No audit entries found.",
            color=discord.Color.dark_grey())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @staff.command(
        name="appoint",
        description="Staff: appoint a staff member (hierarchy-safe).")
    @app_commands.guild_only()
    @app_commands.choices(role=[
        app_commands.Choice(
            name=r.replace("_", " ").title(), value=r)
        for r in service.STAFF_ROLES
    ])
    async def appoint(
        self, interaction: discord.Interaction, user: discord.User,
        role: app_commands.Choice[str],
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        perms = getattr(
            interaction.user, "guild_permissions", None)
        is_owner = interaction.guild is not None and \
            interaction.user.id == interaction.guild.owner_id
        actor_hierarchy = 100 if is_owner else (
            90 if perms and perms.administrator else 50)
        try:
            result = await service.appoint_staff(
                get_pool(), guild_id=interaction.guild_id,
                actor_discord_id=interaction.user.id,
                actor_hierarchy=actor_hierarchy,
                target_discord_id=user.id, role_key=role.value)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"✅ {user.mention} appointed as {role.name} "
            f"(hierarchy {result['hierarchy_level']}).",
            ephemeral=True)

    @staff.command(
        name="verify-partner",
        description="Staff: verify a partner server.")
    @app_commands.guild_only()
    async def verify_partner(
        self, interaction: discord.Interaction, guild_id: str,
        verified: bool = True,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction, "PARTNER_REVIEW"):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        try:
            await service.verify_partner(
                get_pool(), guild_id=int(guild_id),
                staff_discord_id=interaction.user.id,
                verified=verified)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            "✅ Partner verified." if verified
            else "✅ Partner unverified.", ephemeral=True)

    @staff.command(
        name="permission-set",
        description="Staff: grant/revoke a role permission.")
    @app_commands.guild_only()
    async def permission_set(
        self, interaction: discord.Interaction,
        role: discord.Role, permission: str, grant: bool = True,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction, "STAFF_MANAGE"):
            await interaction.followup.send(
                "⛔ STAFF_MANAGE permission required.", ephemeral=True)
            return
        perms = getattr(interaction.user, "guild_permissions", None)
        is_owner = interaction.guild is not None and \
            interaction.user.id == interaction.guild.owner_id
        hierarchy = 100 if is_owner else (
            90 if perms and perms.administrator else 50)
        try:
            await configure_role_permission(
                get_pool(), guild_id=interaction.guild_id,
                actor_discord_id=interaction.user.id,
                actor_hierarchy=hierarchy,
                discord_role_id=role.id,
                role_key=f"ROLE_{role.id}",
                display_name=role.name,
                permission_key=permission.strip().upper(),
                hierarchy_level=50, grant=grant)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error} Options: {', '.join(PERMISSIONS)}",
                ephemeral=True)
            return
        await interaction.followup.send(
            f"✅ {permission.upper()} "
            f"{'granted to' if grant else 'revoked from'} "
            f"{role.mention}.", ephemeral=True)

    @staff.command(
        name="permission-override",
        description="Staff: ALLOW/DENY/CLEAR member override.")
    @app_commands.guild_only()
    async def permission_override(
        self, interaction: discord.Interaction,
        user: discord.User, permission: str, effect: str,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction, "STAFF_MANAGE"):
            await interaction.followup.send(
                "⛔ STAFF_MANAGE permission required.", ephemeral=True)
            return
        try:
            await set_member_override(
                get_pool(), guild_id=interaction.guild_id,
                actor_discord_id=interaction.user.id,
                target_discord_id=user.id,
                permission_key=permission.strip().upper(),
                effect=effect.strip().upper())
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"✅ Override {effect.upper()} set for {user.mention} "
            f"on {permission.upper()}.", ephemeral=True)


    # V47: five-command mode removes /middleman and /security,
    # so their staff actions live under /staff, delegating to
    # the original cog callbacks (same services, permission
    # keys, registry and alert behaviour — no drift).
    async def _delegate(self, interaction, cog_name, method,
                        *args):
        cog = self.bot.get_cog(cog_name)
        if cog is None:
            await interaction.response.send_message(
                "⚠️ That module is not loaded.", ephemeral=True)
            return
        await getattr(cog, method).callback(cog, interaction,
                                            *args)

    @staff.command(
        name="middleman-application",
        description="Staff: approve/reject a middleman application.")
    @app_commands.guild_only()
    async def middleman_application(
        self, interaction: discord.Interaction,
        application_id: int, approve: bool, reason: str,
    ):
        await self._delegate(
            interaction, "Middleman", "staff_application",
            application_id, approve, reason)

    @staff.command(
        name="middleman-offer",
        description="Staff: offer/re-offer a middleman deal.")
    @app_commands.guild_only()
    async def middleman_offer(
        self, interaction: discord.Interaction, deal_id: int,
    ):
        await self._delegate(
            interaction, "Middleman", "offer", deal_id)

    @staff.command(
        name="middleman-suspend",
        description="Staff: emergency suspend/unsuspend a middleman.")
    @app_commands.guild_only()
    async def middleman_suspend(
        self, interaction: discord.Interaction,
        user: discord.User, suspended: bool, reason: str,
    ):
        await self._delegate(
            interaction, "Middleman", "staff_suspend",
            user, suspended, reason)

    @staff.command(
        name="security-decide",
        description="Staff: move a scam case through investigation.")
    @app_commands.guild_only()
    @app_commands.choices(status=[
        app_commands.Choice(name=s.replace("_", " ").title(),
                           value=s)
        for s in ("UNDER_INVESTIGATION", "CONFIRMED",
                  "REJECTED", "CLEARED")
    ])
    async def security_decide(
        self, interaction: discord.Interaction, case_id: int,
        status: app_commands.Choice[str], reason: str,
    ):
        await self._delegate(
            interaction, "Security", "staff_decide",
            case_id, status, reason)

    @staff.command(
        name="admin-redeem",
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
        name="admin-revoke",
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


async def setup(bot):
    await bot.add_cog(PartnerStaff(bot))
