"""Middleman panel (Milestone E). Money models stay gated."""

import logging
import secrets
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks

from kat_market.database.connection import get_pool
from kat_market.services.middleman import (
    accept_offer,
    apply_middleman,
    cancel_deal,
    confirm_deal,
    decide_application,
    dispute_deal,
    offer_deal,
    record_ticket_channel,
    request_deal,
    set_availability,
    suspend_middleman,
)
from kat_market.services.object_storage import (
    delete_object,
    upload_object,
)
from kat_market.services.staff_permissions import has_permission
from kat_market.utils.interactions import (
    KATModal, KATView, safe_defer)

logger = logging.getLogger("kat_market.middleman_cog")


class ApplyModal(KATModal, title="Middleman Application"):
    phone = discord.ui.TextInput(
        label="Phone number (private, staff only)", max_length=32)
    deposit = discord.ui.TextInput(
        label="In-game deposit amount", max_length=20)
    screenshots = discord.ui.Label(
        text="3 character screenshots + deposit proof (4 images)",
        component=discord.ui.FileUpload(
            custom_id="kat:middleman:apply",
            min_values=4, max_values=4, required=True),
    )

    async def on_submit(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        from kat_market.cogs.marketplace import read_uploaded_image
        uploaded = []
        try:
            deposit_amount = int(
                str(self.deposit.value).replace(",", "").strip())
            keys = []
            files = self.screenshots.component.values or []
            for index, attachment in enumerate(files):
                data, content_type, extension = \
                    await read_uploaded_image(attachment)
                key = (
                    f"middleman/{interaction.guild_id}/"
                    f"{interaction.user.id}/"
                    f"{secrets.token_hex(6)}/{index}.{extension}")
                await upload_object(
                    object_key=key, data=data,
                    content_type=content_type)
                uploaded.append(key)
                keys.append(key)
            app = await apply_middleman(
                get_pool(), guild_id=interaction.guild_id,
                applicant_discord_id=interaction.user.id,
                character_screenshot_keys=keys[:3],
                phone_number=str(self.phone.value),
                deposit_amount=deposit_amount,
                deposit_proof_key=keys[3])
        except (ValueError, TypeError) as error:
            for key in uploaded:
                try:
                    await delete_object(object_key=key)
                except Exception:
                    pass
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"🤝 Application #{app['id']} submitted for staff review. "
            "Your phone number and screenshots stay private.",
            ephemeral=True)


class OfferView(KATView):
    """I'm In button; first eligible middleman wins atomically."""

    def __init__(self, cog, deal_id: int):
        super().__init__(timeout=300)
        self.cog = cog
        self.deal_id = deal_id

    @discord.ui.button(label="I'm In", style=discord.ButtonStyle.green)
    async def im_in(self, interaction, button):
        await self.cog._accept(interaction, self.deal_id)


def parse_user_id(raw):
    """Accept a Discord mention (<@123>/<@!123>) or a raw ID."""
    text = str(raw or "").strip()
    if text.startswith("<@") and text.endswith(">"):
        text = text[2:-1].lstrip("!")
    if not text.isdigit():
        raise ValueError(
            "Enter the seller as a mention (@name) or Discord ID.")
    return int(text)


class RequestDealModal(KATModal, title="🤝 Request a Middleman"):
    """Dashboard entry (V47): five-command mode removes
    /middleman, so /kat opens this. Same service calls as the
    old command; fees/deposits stay gated in the service."""

    seller = discord.ui.TextInput(
        label="Seller (@mention or Discord ID)", max_length=40)
    amount = discord.ui.TextInput(
        label="Deal amount (optional)", required=False,
        max_length=20)
    listing_id = discord.ui.TextInput(
        label="Listing ID (optional)", required=False,
        max_length=20)

    def __init__(self, cog=None):
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            seller_id = parse_user_id(self.seller.value)
            amount = (int(str(self.amount.value).replace(",", ""))
                      if str(self.amount.value or "").strip()
                      else None)
            listing_id = (
                int(str(self.listing_id.value).strip())
                if str(self.listing_id.value or "").strip()
                else None)
            deal = await request_deal(
                get_pool(), guild_id=interaction.guild_id,
                buyer_discord_id=interaction.user.id,
                seller_discord_id=seller_id, amount=amount,
                listing_id=listing_id)
            offer = await offer_deal(
                get_pool(), guild_id=interaction.guild_id,
                deal_id=deal["id"])
        except (ValueError, TypeError) as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        if offer is None:
            await interaction.followup.send(
                f"🤝 Deal #{deal['id']} requested. No middleman "
                "is available right now — staff can re-offer it "
                "with `/staff middleman-offer`.", ephemeral=True)
            return
        if self.cog is not None:
            await self.cog._send_offer(interaction, deal, offer)
        await interaction.followup.send(
            f"🤝 Deal #{deal['id']} requested and offered to an "
            "available middleman.", ephemeral=True)


class DealActionModal(KATModal, title="Middleman Deal"):
    """Confirm / dispute / cancel by deal ID (V47 dashboard)."""

    deal_id = discord.ui.TextInput(
        label="Deal ID", max_length=20)
    detail = discord.ui.TextInput(
        label="Your role (confirm) or reason",
        placeholder="buyer / seller / middleman / staff, "
                    "or why you dispute/cancel",
        max_length=300)

    def __init__(self, action, cog=None):
        super().__init__(title={
            "confirm": "✅ Confirm Deal",
            "dispute": "⚠️ Dispute Deal",
            "cancel": "❌ Cancel Deal",
        }[action])
        self.action = action
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            deal_id = int(str(self.deal_id.value).strip())
        except (ValueError, TypeError):
            await interaction.followup.send(
                "⚠️ Deal ID must be a number.", ephemeral=True)
            return
        detail = str(self.detail.value or "").strip()
        try:
            if self.action == "confirm":
                role = detail.lower()
                if role not in ("buyer", "seller", "middleman",
                                "staff"):
                    raise ValueError(
                        "Role must be buyer, seller, middleman "
                        "or staff.")
                if role == "staff" and (
                        self.cog is None
                        or not await self.cog._is_staff(
                            interaction)):
                    await interaction.followup.send(
                        "⛔ Staff confirmation requires staff "
                        "permission.", ephemeral=True)
                    return
                deal = await confirm_deal(
                    get_pool(), guild_id=interaction.guild_id,
                    deal_id=deal_id,
                    actor_discord_id=interaction.user.id,
                    role=role)
                await interaction.followup.send(
                    f"✅ {role.title()} confirmation recorded. "
                    f"Deal #{deal_id}: **{deal['status']}**"
                    + (" — verified sale recorded."
                       if deal["status"] == "COMPLETED" else
                       " — waiting for remaining confirmations."),
                    ephemeral=True)
            elif self.action == "dispute":
                await dispute_deal(
                    get_pool(), guild_id=interaction.guild_id,
                    deal_id=deal_id,
                    actor_discord_id=interaction.user.id,
                    reason=detail)
                await interaction.followup.send(
                    "⚠️ Deal disputed. Staff supervision "
                    "requested; do not complete payment until "
                    "staff resolve it.", ephemeral=True)
            else:
                staff = bool(self.cog is not None
                             and await self.cog._is_staff(
                                 interaction))
                await cancel_deal(
                    get_pool(), guild_id=interaction.guild_id,
                    deal_id=deal_id,
                    actor_discord_id=interaction.user.id,
                    reason=detail, staff=staff)
                await interaction.followup.send(
                    "✅ Deal cancelled.", ephemeral=True)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)


class Middleman(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        if not self._offer_fallback_loop.is_running():
            self._offer_fallback_loop.start()

    async def cog_unload(self):
        self._offer_fallback_loop.cancel()

    @tasks.loop(seconds=60)
    async def _offer_fallback_loop(self):
        """Expire unanswered offers, offer next eligible middleman."""
        try:
            pool = get_pool()
            async with pool.acquire() as connection:
                expired = await connection.fetch(
                    """
                    UPDATE deal_offers SET status='EXPIRED'
                    WHERE status='PENDING' AND expires_at <= NOW()
                    RETURNING deal_id, guild_id
                    """)
            seen = set()
            for row in expired:
                key = (row["guild_id"], row["deal_id"])
                if key in seen:
                    continue
                seen.add(key)
                offer = await offer_deal(
                    pool, guild_id=int(row["guild_id"]),
                    deal_id=row["deal_id"])
                if offer is not None:
                    guild = self.bot.get_guild(int(row["guild_id"]))
                    if guild is not None:
                        class _Ctx:
                            pass
                        ctx = _Ctx(); ctx.guild = guild
                        await self._send_offer(
                            ctx, {"id": row["deal_id"]}, offer)
        except Exception:
            logger.exception("Offer fallback loop failed.")

    @_offer_fallback_loop.before_loop
    async def _before_offer_loop(self):
        await self.bot.wait_until_ready()

    async def _is_staff(self, interaction, permission="MIDDLEMAN_MANAGE") -> bool:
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

    group = app_commands.Group(
        name="middleman", description="KAT Middleman service.")

    @group.command(
        name="apply", description="Apply to become a middleman.")
    @app_commands.guild_only()
    async def apply(self, interaction: discord.Interaction):
        await interaction.response.send_modal(ApplyModal())

    @group.command(
        name="available",
        description="Set your middleman availability.")
    @app_commands.guild_only()
    async def available(
        self, interaction: discord.Interaction, available: bool
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            await set_availability(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id,
                available=available)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            "🟢 You are available for deals." if available
            else "⚪ You are unavailable.", ephemeral=True)

    @group.command(
        name="request",
        description="Request a middleman for a deal.")
    @app_commands.guild_only()
    async def request(
        self, interaction: discord.Interaction,
        seller: discord.User, amount: Optional[int] = None,
        listing_id: Optional[int] = None,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            deal = await request_deal(
                get_pool(), guild_id=interaction.guild_id,
                buyer_discord_id=interaction.user.id,
                seller_discord_id=seller.id, amount=amount,
                listing_id=listing_id)
            offer = await offer_deal(
                get_pool(), guild_id=interaction.guild_id,
                deal_id=deal["id"])
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        if offer is None:
            await interaction.followup.send(
                f"🤝 Deal #{deal['id']} requested. No middleman is "
                "available right now — staff can re-offer it with "
                "`/staff middleman-offer`.", ephemeral=True)
            return
        await self._send_offer(interaction, deal, offer)
        await interaction.followup.send(
            f"🤝 Deal #{deal['id']} requested and offered to an "
            "available middleman.", ephemeral=True)

    async def _send_offer(self, interaction, deal, offer):
        try:
            user = self.bot.get_user(
                int(offer["middleman_discord_id"])) or \
                await self.bot.fetch_user(
                    int(offer["middleman_discord_id"]))
            await user.send(
                f"🤝 Middleman offer: deal #{deal['id']} in "
                f"**{interaction.guild.name}**. First to accept "
                "is assigned. Ticket opens only after assignment.",
                view=OfferView(self, deal["id"]))
        except Exception:
            logger.warning("Middleman offer DM failed.")

    @group.command(
        name="offer", description="Staff: offer/re-offer a deal.")
    @app_commands.guild_only()
    async def offer(
        self, interaction: discord.Interaction, deal_id: int
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        try:
            offer = await offer_deal(
                get_pool(), guild_id=interaction.guild_id,
                deal_id=deal_id)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        if offer is None:
            await interaction.followup.send(
                "⚠️ No eligible middleman available.", ephemeral=True)
            return
        await self._send_offer(
            interaction, {"id": deal_id}, offer)
        await interaction.followup.send(
            "✅ Offer sent to the next eligible middleman.",
            ephemeral=True)

    @group.command(
        name="accept", description="Accept a middleman deal (I'm In).")
    @app_commands.guild_only()
    async def accept(
        self, interaction: discord.Interaction, deal_id: int
    ):
        await self._accept(interaction, deal_id)

    async def _accept(self, interaction, deal_id: int):
        if not interaction.response.is_done():
            await safe_defer(interaction, 
                ephemeral=True, thinking=True)
        guild_id = interaction.guild_id
        if guild_id is None:
            await interaction.followup.send(
                "⚠️ Use `/middleman accept` inside the server.",
                ephemeral=True)
            return
        try:
            deal = await accept_offer(
                get_pool(), guild_id=guild_id, deal_id=deal_id,
                middleman_discord_id=interaction.user.id)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        # Private ticket ONLY after assignment.
        ticket_note = ""
        guild = interaction.guild
        if guild is not None:
            overwrites = {
                guild.default_role: discord.PermissionOverwrite(
                    view_channel=False),
                guild.me: discord.PermissionOverwrite(
                    view_channel=True, send_messages=True),
            }
            for user_id in (deal["buyer_discord_id"],
                            deal["seller_discord_id"],
                            deal["middleman_discord_id"]):
                member = guild.get_member(int(user_id))
                if member is not None:
                    overwrites[member] = discord.PermissionOverwrite(
                        view_channel=True, send_messages=True)
            try:
                channel = await guild.create_text_channel(
                    f"deal-{deal_id}", overwrites=overwrites,
                    reason="KAT middleman deal ticket")
                await record_ticket_channel(
                    get_pool(), guild_id=guild_id, deal_id=deal_id,
                    channel_id=channel.id)
                await channel.send(
                    f"🤝 **Deal #{deal_id}** — buyer "
                    f"<@{deal['buyer_discord_id']}>, seller "
                    f"<@{deal['seller_discord_id']}>, middleman "
                    f"<@{deal['middleman_discord_id']}>. "
                    "Complete the deal here. Everyone confirms with "
                    "`/kat` → Middleman → Confirm Deal; staff confirm last. "
                    "KAT never holds or transfers real money.")
                ticket_note = f" Ticket: {channel.mention}."
                async with get_pool().acquire() as connection:
                    await connection.execute(
                        "UPDATE deals SET ticket_status='CREATED' "
                        "WHERE id=$1", deal_id)
            except Exception:
                logger.exception("Deal ticket creation failed.")
                ticket_note = (
                    " Ticket creation failed and is queued for "
                    "staff retry.")
                try:
                    async with get_pool().acquire() as connection:
                        await connection.execute(
                            "UPDATE deals SET "
                            "ticket_status='RETRY_QUEUED' WHERE id=$1",
                            deal_id)
                except Exception:
                    pass
        await interaction.followup.send(
            f"✅ You are assigned to deal #{deal_id}.{ticket_note}",
            ephemeral=True)

    @group.command(
        name="confirm",
        description="Confirm your part of a deal.")
    @app_commands.guild_only()
    @app_commands.choices(role=[
        app_commands.Choice(name=r.title(), value=r)
        for r in ("buyer", "seller", "middleman", "staff")
    ])
    async def confirm(
        self, interaction: discord.Interaction, deal_id: int,
        role: app_commands.Choice[str],
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if role.value == "staff" and not await self._is_staff(
                interaction):
            await interaction.followup.send(
                "⛔ Staff confirmation requires staff permission.",
                ephemeral=True)
            return
        try:
            deal = await confirm_deal(
                get_pool(), guild_id=interaction.guild_id,
                deal_id=deal_id, actor_discord_id=interaction.user.id,
                role=role.value)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"✅ {role.name} confirmation recorded. Deal "
            f"#{deal_id}: **{deal['status']}**"
            + (" — verified sale recorded."
               if deal["status"] == "COMPLETED" else
               " — waiting for remaining confirmations."),
            ephemeral=True)

    @group.command(
        name="dispute", description="Dispute an active deal.")
    @app_commands.guild_only()
    async def dispute(
        self, interaction: discord.Interaction, deal_id: int,
        reason: str,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            await dispute_deal(
                get_pool(), guild_id=interaction.guild_id,
                deal_id=deal_id, actor_discord_id=interaction.user.id,
                reason=reason)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            "⚠️ Deal disputed. Staff supervision requested; do not "
            "complete payment until staff resolve it.",
            ephemeral=True)

    @group.command(
        name="cancel", description="Cancel a deal.")
    @app_commands.guild_only()
    async def cancel(
        self, interaction: discord.Interaction, deal_id: int,
        reason: str,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        staff = await self._is_staff(interaction)
        try:
            await cancel_deal(
                get_pool(), guild_id=interaction.guild_id,
                deal_id=deal_id, actor_discord_id=interaction.user.id,
                reason=reason, staff=staff)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            "✅ Deal cancelled.", ephemeral=True)

    @group.command(
        name="staff-application",
        description="Staff: approve/reject a middleman application.")
    @app_commands.guild_only()
    async def staff_application(
        self, interaction: discord.Interaction, application_id: int,
        approve: bool, reason: str,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        try:
            row = await decide_application(
                get_pool(), guild_id=interaction.guild_id,
                application_id=application_id,
                staff_discord_id=interaction.user.id,
                approve=approve, reason=reason)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"✅ Application #{application_id} → {row['status']}. "
            "Collateral, if any, is recorded as a liability only.",
            ephemeral=True)

    @group.command(
        name="staff-suspend",
        description="Staff: emergency suspend/unsuspend a middleman.")
    @app_commands.guild_only()
    async def staff_suspend(
        self, interaction: discord.Interaction, user: discord.User,
        suspended: bool, reason: str,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        try:
            await suspend_middleman(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=user.id,
                staff_discord_id=interaction.user.id,
                suspended=suspended, reason=reason)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            "✅ Middleman suspended." if suspended
            else "✅ Middleman unsuspended.", ephemeral=True)

    @group.command(
        name="staff-ticket-retry",
        description="Staff: retry creating a deal ticket.")
    @app_commands.guild_only()
    async def staff_ticket_retry(
        self, interaction: discord.Interaction, deal_id: int
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        async with get_pool().acquire() as connection:
            deal = await connection.fetchrow(
                "SELECT * FROM deals WHERE id=$1 AND guild_id=$2",
                deal_id, str(interaction.guild_id))
        if deal is None or deal["status"] not in (
                "ASSIGNED", "DISPUTED"):
            await interaction.followup.send(
                "⚠️ No assigned deal with that ID.", ephemeral=True)
            return
        if deal["ticket_channel_id"]:
            await interaction.followup.send(
                "✅ Ticket already exists: "
                f"<#{deal['ticket_channel_id']}>.", ephemeral=True)
            return
        guild = interaction.guild
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(
                view_channel=False),
            guild.me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True),
        }
        for user_id in (deal["buyer_discord_id"],
                        deal["seller_discord_id"],
                        deal["middleman_discord_id"]):
            member = guild.get_member(int(user_id)) if user_id else None
            if member is not None:
                overwrites[member] = discord.PermissionOverwrite(
                    view_channel=True, send_messages=True)
        try:
            channel = await guild.create_text_channel(
                f"deal-{deal_id}", overwrites=overwrites,
                reason="KAT middleman deal ticket (retry)")
        except Exception:
            logger.exception("Deal ticket retry failed.")
            await interaction.followup.send(
                "⚠️ Ticket creation failed again; assignment is "
                "preserved and remains queued for retry.",
                ephemeral=True)
            return
        await record_ticket_channel(
            get_pool(), guild_id=interaction.guild_id,
            deal_id=deal_id, channel_id=channel.id)
        async with get_pool().acquire() as connection:
            await connection.execute(
                "UPDATE deals SET ticket_status='CREATED' "
                "WHERE id=$1", deal_id)
        await channel.send(
            f"🤝 **Deal #{deal_id}** ticket recovered. Buyer "
            f"<@{deal['buyer_discord_id']}>, seller "
            f"<@{deal['seller_discord_id']}>, middleman "
            f"<@{deal['middleman_discord_id']}>.")
        await interaction.followup.send(
            f"✅ Ticket created: {channel.mention}.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Middleman(bot))
