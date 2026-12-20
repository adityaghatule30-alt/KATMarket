"""KAT Network commands + syndication worker (V15)."""

import logging

import discord
from discord import app_commands
from discord.ext import commands, tasks

from kat_market.database.connection import get_pool
from kat_market.services import multi_server as ms
from kat_market.services import network as net
from kat_market.services.vehicle_reviews import get_channel_binding
from kat_market.utils.interactions import (
    KATView, safe_defer, safe_edit_original, safe_error)

logger = logging.getLogger("kat_market.network")

CATEGORY_CHANNELS = {
    "CAR": "VEHICLE_LISTINGS", "SKIN": "SKIN_LISTINGS",
    "PROPERTY": "PROPERTY_LISTINGS",
    "BUSINESS": "BUSINESS_LISTINGS", "OTHER": "OTHER_LISTINGS",
}


def _is_admin(interaction) -> bool:
    member = interaction.user
    return bool(interaction.guild
                and isinstance(member, discord.Member)
                and (member.guild_permissions.administrator
                     or member.guild_permissions.manage_guild
                     or member.id == interaction.guild.owner_id))


async def _deny(interaction, message):
    await safe_error(interaction, message)


def listing_embed(ctx, status_note=None):
    embed = discord.Embed(
        title=f"{ctx['title']} — {ctx['public_id']}",
        description=(
            f"**Asking price:** {ctx['asking_price']:,}\n"
            f"**Category:** {ctx['category']}\n"
            f"**Origin server:** "
            f"{ctx.get('origin_guild_name') or ctx['origin_guild_id']}\n"
            f"**Seller:** <@{ctx['seller_discord_id']}>\n"
            + (f"**Status:** {status_note}\n" if status_note else "")
            + "\nShared via KAT Network. This is a synchronised "
              "mirror of the original listing."))
    return embed


class NetworkListingView(KATView):
    """Persistent buttons on syndicated posts."""

    def __init__(self, public_id_value=None):
        super().__init__(timeout=None)
        self.public_id_value = public_id_value

    def _pid(self, interaction):
        if self.public_id_value:
            return self.public_id_value
        # Recover from embed title "Title — KAT-XXX-000001".
        try:
            title = interaction.message.embeds[0].title
            return title.rsplit("—", 1)[-1].strip()
        except Exception:
            return None

    @discord.ui.button(label="I'm Interested",
                       style=discord.ButtonStyle.success,
                       custom_id="katnet:interested")
    async def interested(self, interaction, button):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        pid = self._pid(interaction)
        try:
            inquiry = await net.create_inquiry(
                get_pool(), public_id_value=pid,
                buyer_discord_id=interaction.user.id,
                buyer_guild_id=interaction.guild_id)
        except ValueError as exc:
            return await _deny(interaction, str(exc))
        await safe_edit_original(interaction, 
            f"✅ Inquiry **#{inquiry['id']}** sent to the seller "
            f"for `{pid}`. They'll be notified; use "
            "`/network inquiries` to track it.")

    @discord.ui.button(label="Report Listing",
                       style=discord.ButtonStyle.danger,
                       custom_id="katnet:report")
    async def report(self, interaction, button):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        pid = self._pid(interaction)
        await net.report_listing(
            get_pool(), public_id_value=pid,
            reporter_discord_id=interaction.user.id,
            reporter_guild_id=interaction.guild_id,
            reason="Reported from syndicated post")
        await safe_edit_original(interaction, 
            "Report recorded for network staff review.")


class Network(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.worker.start()

    def cog_unload(self):
        self.worker.cancel()

    async def cog_load(self):
        self.bot.add_view(NetworkListingView())

    # --- worker -----------------------------------------------------
    @tasks.loop(seconds=60)
    async def worker(self):
        try:
            pool = get_pool()
            await net.scan_approved(pool)
            jobs = await net.claim_jobs(pool, limit=20)
            for job in jobs:
                try:
                    await self._run_job(pool, job)
                    await net.complete_job(pool, job["id"])
                except Exception as exc:
                    logger.warning("Network job %s failed: %s",
                                   job["id"], exc)
                    await net.fail_job(pool, job["id"], str(exc))
        except Exception:
            logger.exception("KAT Network worker failed")

    @worker.before_loop
    async def before_worker(self):
        await self.bot.wait_until_ready()

    async def _run_job(self, pool, job):
        action = job["action"]
        if action == "SEND_INQUIRY_NOTIFICATION":
            snap_id = job["snapshot_id"]
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT seller_discord_id, public_id, title "
                    "FROM network_listing_snapshots WHERE id=$1",
                    snap_id)
            if row:
                user = self.bot.get_user(
                    int(row["seller_discord_id"])) or \
                    await self.bot.fetch_user(
                        int(row["seller_discord_id"]))
                await user.send(
                    f"📩 New KAT Network inquiry for "
                    f"**{row['title']}** (`{row['public_id']}`). "
                    "Use `/network inquiries` to view it.")
            return
        ctx = await net.get_publication_context(
            pool, job["publication_id"])
        if ctx is None:
            return
        dest_guild = self.bot.get_guild(
            int(job["destination_guild_id"]))
        if dest_guild is None:
            raise RuntimeError("Destination guild unavailable")
        if action == "CREATE_PUBLICATION":
            if ctx["status"] == "HIDDEN":
                return
            channel_id = await get_channel_binding(
                pool, guild_id=dest_guild.id,
                channel_key=CATEGORY_CHANNELS.get(
                    ctx["category"], "MARKETPLACE_LISTINGS"))
            if not channel_id:
                channel_id = await get_channel_binding(
                    pool, guild_id=dest_guild.id,
                    channel_key="MARKETPLACE_LISTINGS")
            if not channel_id:
                raise RuntimeError(
                    "No marketplace channel configured")
            channel = dest_guild.get_channel(int(channel_id))
            if channel is None:
                raise RuntimeError("Configured channel missing")
            if ctx.get("message_id"):
                return  # idempotent: already posted
            message = await channel.send(
                embed=listing_embed(ctx),
                view=NetworkListingView(ctx["public_id"]))
            await net.record_publication_message(
                pool, publication_id=ctx["id"],
                channel_id=channel.id, message_id=message.id)
            return
        # Update / sold / remove / expire on existing message.
        if not ctx.get("message_id") or not ctx.get("channel_id"):
            await net.set_publication_status(
                pool, ctx["id"],
                {"MARK_SOLD": "SOLD", "REMOVE_PUBLICATION": "REMOVED",
                 "EXPIRE_PUBLICATION": "EXPIRED"}.get(
                     action, ctx["status"]))
            return
        channel = dest_guild.get_channel(int(ctx["channel_id"]))
        if channel is None:
            raise RuntimeError("Publication channel missing")
        try:
            message = await channel.fetch_message(
                int(ctx["message_id"]))
        except discord.NotFound:
            await net.set_publication_status(
                pool, ctx["id"], "REMOVED")
            return
        if action == "UPDATE_PUBLICATION":
            await message.edit(embed=listing_embed(ctx),
                               view=NetworkListingView(
                                   ctx["public_id"]))
        elif action == "MARK_SOLD":
            await message.edit(
                embed=listing_embed(ctx, "SOLD"), view=None)
            await net.set_publication_status(pool, ctx["id"], "SOLD")
        elif action in ("REMOVE_PUBLICATION", "EXPIRE_PUBLICATION"):
            await message.delete()
            await net.set_publication_status(
                pool, ctx["id"],
                "EXPIRED" if action == "EXPIRE_PUBLICATION"
                else "REMOVED")

    # --- commands ---------------------------------------------------
    network = app_commands.Group(
        name="network", description="KAT Network cross-server "
        "marketplace", guild_only=True)

    @network.command(name="setup",
                     description="About joining KAT Network")
    async def setup_cmd(self, interaction):
        await interaction.response.send_message(
            "**KAT Network** shares your server's approved public "
            "listings with other participating servers, and "
            "receives theirs. Private evidence, licence "
            "screenshots and staff data never leave your server.\n"
            "Admin: `/network join` to request membership, then "
            "`/network settings` to configure publishing/"
            "receiving. Nothing is shared until membership is "
            "approved, settings are on, and the seller consents.",
            ephemeral=True)

    @network.command(name="join",
                     description="Request KAT Network membership")
    @app_commands.describe(
        accept_terms="Accept network sharing terms")
    async def join(self, interaction, accept_terms: bool):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        try:
            member = await net.request_join(
                get_pool(), guild_id=interaction.guild_id,
                actor_discord_id=interaction.user.id,
                accept_terms=accept_terms)
        except ValueError as exc:
            return await _deny(interaction, str(exc))
        await safe_edit_original(interaction, 
            f"Membership status: **{member['status']}**. "
            "A global network admin approves new servers.")

    @network.command(name="leave",
                     description="Leave KAT Network")
    async def leave(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        await net.leave_network(
            get_pool(), guild_id=interaction.guild_id,
            actor_discord_id=interaction.user.id)
        await safe_edit_original(interaction, 
            "Left KAT Network. Future sharing stopped; existing "
            "mirrors are being removed; history preserved.")

    @network.command(name="status",
                     description="This server's network status")
    async def status(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        pool = get_pool()
        member = await net.get_membership(
            pool, interaction.guild_id)
        settings = await net.get_settings(
            pool, interaction.guild_id)
        await safe_edit_original(interaction, 
            f"Status: **{member['status'] if member else 'NOT_JOINED'}**\n"
            f"Publish: {settings['publish_mode']} "
            f"{settings['publish_categories']}\n"
            f"Receive: {settings['receive_mode']} "
            f"{settings['receive_categories']}")

    @network.command(name="settings",
                     description="Configure publish/receive modes")
    @app_commands.describe(
        publish_mode="AUTO, MANUAL or OFF",
        receive_mode="AUTO, REVIEW or OFF",
        publish_categories="Comma list e.g. CAR,SKIN (empty=all)",
        receive_categories="Comma list e.g. CAR,SKIN (empty=all)")
    async def settings_cmd(self, interaction,
                           publish_mode: str = None,
                           receive_mode: str = None,
                           publish_categories: str = None,
                           receive_categories: str = None):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")

        def parse(value):
            if value is None:
                return None
            return [c.strip().upper() for c in value.split(",")
                    if c.strip()]
        try:
            await net.update_settings(
                get_pool(), guild_id=interaction.guild_id,
                actor_discord_id=interaction.user.id,
                publish_mode=publish_mode.upper()
                if publish_mode else None,
                receive_mode=receive_mode.upper()
                if receive_mode else None,
                publish_categories=parse(publish_categories),
                receive_categories=parse(receive_categories))
        except ValueError as exc:
            return await _deny(interaction, str(exc))
        await safe_edit_original(interaction, 
            "Network settings saved for this server.")

    @network.command(name="connections",
                     description="Network servers and activity")
    async def connections(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        pool = get_pool()
        stats = await net.analytics(pool)
        await safe_edit_original(interaction, 
            f"Active network servers: {stats['active_servers']}\n"
            f"Original listings: {stats['original_listings']}\n"
            f"Publications: {stats['publications']}\n"
            f"Inquiries: {stats['inquiries']}")

    @network.command(name="invite",
                     description="How to invite another server")
    async def invite(self, interaction):
        await interaction.response.send_message(
            "Invite KAT Market to the other server with the bot "
            "invite link, run `/setup` there, then "
            "`/network join`. A global admin approves membership.",
            ephemeral=True)

    @network.command(name="disconnect",
                     description="Disconnect from KAT Network")
    async def disconnect(self, interaction):
        await self.leave.callback(self, interaction)

    @network.command(name="admin",
                     description="Global network administration")
    @app_commands.describe(
        action="approve, suspend or analytics",
        guild_id="Target server ID")
    async def admin(self, interaction, action: str,
                    guild_id: str = None):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        pool = get_pool()
        if not await ms.is_global_owner(pool, interaction.user.id):
            return await _deny(
                interaction, "Global network admin only.")
        if action == "analytics":
            stats = await net.analytics(pool)
            return await safe_edit_original(interaction, 
                str(stats))
        try:
            gid = int(guild_id)
        except (TypeError, ValueError):
            return await _deny(interaction, "Invalid server ID.")
        if action == "approve":
            await net.approve_member(
                pool, guild_id=gid,
                actor_discord_id=interaction.user.id)
        elif action == "suspend":
            await net.suspend_member(
                pool, guild_id=gid,
                actor_discord_id=interaction.user.id)
        else:
            return await _deny(interaction, "Unknown action.")
        await safe_edit_original(interaction, 
            f"Server `{gid}`: {action} done.")

    @network.command(name="share",
                     description="Share/unshare your listing")
    @app_commands.describe(
        kind="CAR or MARKETPLACE", listing_id="Your listing ID",
        share="True = share with KAT Network")
    async def share(self, interaction, kind: str, listing_id: int,
                    share: bool):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        source_table = ("VEHICLE" if kind.upper() == "CAR"
                        else "MARKETPLACE")
        pool = get_pool()
        if share:
            await net.set_consent(
                pool, source_table=source_table,
                listing_id=listing_id,
                guild_id=interaction.guild_id,
                seller_discord_id=interaction.user.id, consent=True)
            result = await net.syndicate_listing(
                pool, source_table=source_table,
                listing_id=listing_id)
            await safe_edit_original(interaction, 
                f"Sharing on. Syndicated to "
                f"{result.get('syndicated', 0)} server(s)"
                + (f" ({result['reason']})"
                   if result.get("reason") else "")
                + ".")
        else:
            await net.withdraw_consent(
                pool, source_table=source_table,
                listing_id=listing_id,
                guild_id=interaction.guild_id,
                seller_discord_id=interaction.user.id)
            await safe_edit_original(interaction, 
                "Sharing off; network mirrors are being removed.")

    @network.command(name="search",
                     description="Search network listings")
    @app_commands.describe(
        query="Item name", category="CAR/SKIN/PROPERTY/BUSINESS/OTHER",
        min_price="Minimum asking price",
        max_price="Maximum asking price")
    async def search(self, interaction, query: str = None,
                     category: str = None, min_price: int = None,
                     max_price: int = None):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        results = await net.search(
            get_pool(), query=query,
            category=category.upper() if category else None,
            min_price=min_price, max_price=max_price)
        if not results:
            return await _deny(interaction, "No listings found.")
        lines = [
            f"• **{r['title']}** (`{r['public_id']}`) — "
            f"{r['asking_price']:,} — {r['category']} — from "
            f"{r['origin_guild_name'] or r['origin_guild_id']}"
            for r in results]
        await safe_edit_original(interaction, 
            "\n".join(lines)[:1900])

    @network.command(name="browse",
                     description="Browse latest network listings")
    async def browse(self, interaction):
        await self.search.callback(self, interaction)

    @network.command(name="listing",
                     description="View a network listing")
    @app_commands.describe(public_id="e.g. KAT-VEH-000145")
    async def listing(self, interaction, public_id: str):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        results = await net.search(get_pool(), limit=100)
        match = [r for r in results
                 if r["public_id"] == public_id.upper()]
        if not match:
            return await _deny(
                interaction, "Listing not found or unavailable.")
        r = match[0]
        await safe_edit_original(interaction, 
            f"**{r['title']}** (`{r['public_id']}`) — "
            f"{r['asking_price']:,} — {r['category']} — origin "
            f"{r['origin_guild_name'] or r['origin_guild_id']}. "
            "Use I'm Interested on its post or "
            "`/network inquiries`.")

    @network.command(name="inquiries",
                     description="Your network inquiries")
    async def inquiries(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        rows = await net.list_inquiries(
            get_pool(), discord_id=interaction.user.id)
        if not rows:
            return await _deny(interaction, "No inquiries yet.")
        lines = [
            f"• #{r['id']} **{r['title']}** (`{r['public_id']}`) "
            f"— {r['status']}" for r in rows]
        await safe_edit_original(interaction, 
            "\n".join(lines)[:1900])

    @network.command(name="hide",
                     description="Hide a syndicated post locally")
    @app_commands.describe(publication_id="Publication ID")
    async def hide(self, interaction, publication_id: int):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        try:
            await net.hide_local(
                get_pool(), publication_id=publication_id,
                guild_id=interaction.guild_id,
                actor_discord_id=interaction.user.id)
        except ValueError as exc:
            return await _deny(interaction, str(exc))
        await safe_edit_original(interaction, 
            "Hidden in this server only. Source listing "
            "unchanged.")

    @network.command(name="block",
                     description="Block a source server")
    @app_commands.describe(guild_id="Source server ID",
                           category="Optional category")
    async def block(self, interaction, guild_id: str,
                    category: str = None):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        try:
            await net.block_source(
                get_pool(), guild_id=interaction.guild_id,
                blocked_guild_id=int(guild_id),
                category=category.upper() if category else None,
                actor_discord_id=interaction.user.id)
        except (ValueError, TypeError) as exc:
            return await _deny(interaction, str(exc))
        await safe_edit_original(interaction, 
            "Source blocked for this server.")


async def setup(bot):
    await bot.add_cog(Network(bot))
