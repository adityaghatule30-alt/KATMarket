"""Vehicle listing staff approval: buttons, commands and Discord effects.

Flow:
    submission posts a public PENDING listing (car screenshot only) and
    a private staff review copy (car + licence screenshots) with
    Approve / Reject / View Evidence buttons.

    Approve  -> atomic DB decision, public embed becomes
                "✅ VERIFIED LISTING", review copy shows APPROVED with
                buttons disabled, seller is DM'd.
    Reject   -> reason modal, atomic DB decision, public message is
                removed, review copy shows REJECTED with buttons
                disabled, seller is DM'd with the reason. Listing and
                evidence rows are preserved.
    Evidence -> authorised staff only; both screenshots are downloaded
                from the private bucket and sent ephemerally. No public
                licence URL is ever created.

Buttons use stable custom IDs and dynamic items, and pending review
views are re-registered from the database on startup, so they keep
working after bot restarts, reconnects and cog reloads.

A committed database decision is never rolled back because a later
Discord edit, deletion or DM failed. Those side effects are queued
in ``discord_action_queue`` with dedupe keys and retried with
backoff (background loop + ``/market_reconcile``), so a failed DM or
edit recovers without a second decision and without duplicate posts.
"""

import asyncio
import logging
from io import BytesIO
from typing import Any, Dict, Optional, Tuple

import discord
from discord import app_commands
from discord.ext import commands, tasks

from kat_market.database.connection import get_pool
from kat_market.services.discord_actions import (
    ACTION_PUBLIC_DELETE,
    ACTION_PUBLIC_UPDATE,
    ACTION_REVIEW_UPDATE,
    ACTION_SELLER_DM,
    claim_due_actions,
    enqueue_action,
    list_listing_actions,
    mark_action_done,
    mark_action_failed,
)
from kat_market.services.object_storage import download_object
from kat_market.services.staff_permissions import (
    VEHICLE_REVIEW_PERMISSION,
    configure_vehicle_review_role,
    has_permission,
)
from kat_market.services.vehicle_reviews import (
    DECISION_APPROVED,
    DECISION_REJECTED,
    decide_listing,
    get_channel_binding,
    get_listing,
    get_listing_images,
    list_pending_reviews,
    record_message_ids,
    validate_decision,
)
from kat_market.utils.interactions import (
    KATModal, KATView, safe_defer)

logger = logging.getLogger("kat_market.vehicle_review")

STATUS_LINES = {
    "PENDING": "🟠 Pending Staff Verification",
    "APPROVED": "✅ VERIFIED LISTING",
    "REJECTED": "🔴 REJECTED",
    "SOLD": "💰 SOLD",
    "EXPIRED": "⚪ EXPIRED",
}

STATUS_COLORS = {
    "PENDING": discord.Color.orange(),
    "APPROVED": discord.Color.green(),
    "REJECTED": discord.Color.red(),
}


def _format_money(value: Any) -> str:
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return str(value)


def _listing_status(listing: Dict[str, Any]) -> str:
    return str(listing.get("status") or "PENDING").upper()


def build_public_embed(
    listing: Dict[str, Any],
    image_filename: Optional[str] = None,
) -> discord.Embed:
    """Public listing embed. Car screenshot only -- never the licence."""
    status = _listing_status(listing)
    seller_id = listing.get("seller_discord_id")
    embed = discord.Embed(
        title=f"🚗 {listing.get('car_name', 'Vehicle')}",
        description=(
            f"**Listing ID:** `#{listing.get('id')}`\n"
            f"**Seller:** <@{seller_id}>\n\n"
            f"**{STATUS_LINES.get(status, status)}**"
        ),
        color=STATUS_COLORS.get(status, discord.Color.blurple()),
    )
    embed.add_field(
        name="State Price",
        value=_format_money(listing.get("state_price")),
        inline=True,
    )
    embed.add_field(
        name="Selling Price",
        value=_format_money(listing.get("asking_price")),
        inline=True,
    )
    embed.add_field(
        name="Previous Owners",
        value=str(listing.get("number_of_owners", "?")),
        inline=True,
    )
    if image_filename:
        embed.set_image(url=f"attachment://{image_filename}")
    embed.set_footer(text="KAT Market • Grand Mobile RP Server 2")
    return embed


def build_review_embed(
    listing: Dict[str, Any],
    image_filename: Optional[str] = None,
) -> discord.Embed:
    """Private staff review embed with the full decision state."""
    status = _listing_status(listing)
    seller_id = listing.get("seller_discord_id")
    embed = discord.Embed(
        title=f"Vehicle Submission #{listing.get('id')}",
        description=(
            "Staff review copy. The licence screenshot is private "
            "evidence and must never be posted publicly."
        ),
        color=STATUS_COLORS.get(status, discord.Color.blurple()),
    )
    embed.add_field(
        name="Listing ID",
        value=f"`#{listing.get('id')}`",
        inline=True,
    )
    embed.add_field(
        name="Status",
        value=f"**{status}**",
        inline=True,
    )
    embed.add_field(
        name="Car Name",
        value=str(listing.get("car_name", "?")),
        inline=False,
    )
    embed.add_field(
        name="State Price",
        value=_format_money(listing.get("state_price")),
        inline=True,
    )
    embed.add_field(
        name="Selling Price",
        value=_format_money(listing.get("asking_price")),
        inline=True,
    )
    embed.add_field(
        name="Previous Owners",
        value=str(listing.get("number_of_owners", "?")),
        inline=True,
    )
    embed.add_field(
        name="Seller",
        value=f"<@{seller_id}> (`{seller_id}`)",
        inline=False,
    )
    reviewer_id = listing.get("reviewed_by_discord_id")
    if reviewer_id:
        embed.add_field(
            name="Reviewed By",
            value=f"<@{reviewer_id}> (`{reviewer_id}`)",
            inline=False,
        )
    if listing.get("rejection_reason"):
        embed.add_field(
            name="Rejection Reason",
            value=str(listing["rejection_reason"])[:1024],
            inline=False,
        )
    embed.add_field(
        name="Evidence",
        value=(
            "Car screenshot and vehicle licence are attached to this "
            "staff copy and retained in private Neon storage. "
            "Use **View Evidence** to retrieve fresh copies."
        ),
        inline=False,
    )
    if image_filename:
        embed.set_image(url=f"attachment://{image_filename}")
    embed.set_footer(text="KAT Market • Vehicle staff review")
    return embed


# ============================================================
# PERSISTENT REVIEW BUTTONS
# ============================================================

class VehicleReviewView(KATView):
    """Approve / Reject / View Evidence with stable custom IDs."""

    def __init__(self, listing_id: int, *, disabled: bool = False):
        super().__init__(timeout=None)
        self.listing_id = int(listing_id)

        approve = discord.ui.Button(
            label="Approve",
            emoji="✅",
            style=discord.ButtonStyle.success,
            custom_id=f"kat:vehicle:approve:{self.listing_id}",
            disabled=disabled,
        )
        approve.callback = self._approve
        self.add_item(approve)

        reject = discord.ui.Button(
            label="Reject",
            emoji="❌",
            style=discord.ButtonStyle.danger,
            custom_id=f"kat:vehicle:reject:{self.listing_id}",
            disabled=disabled,
        )
        reject.callback = self._reject
        self.add_item(reject)

        evidence = discord.ui.Button(
            label="View Evidence",
            emoji="🔒",
            style=discord.ButtonStyle.secondary,
            custom_id=f"kat:vehicle:evidence:{self.listing_id}",
            disabled=disabled,
        )
        evidence.callback = self._evidence
        self.add_item(evidence)

    def _cog(self, interaction: discord.Interaction):
        return interaction.client.get_cog("VehicleReview")

    async def _approve(self, interaction: discord.Interaction):
        cog = self._cog(interaction)
        if cog is None:
            await interaction.response.send_message(
                "Vehicle review is unavailable right now.", ephemeral=True
            )
            return
        await cog.approve_button(interaction, self.listing_id)

    async def _reject(self, interaction: discord.Interaction):
        cog = self._cog(interaction)
        if cog is None:
            await interaction.response.send_message(
                "Vehicle review is unavailable right now.", ephemeral=True
            )
            return
        await cog.reject_button(interaction, self.listing_id)

    async def _evidence(self, interaction: discord.Interaction):
        cog = self._cog(interaction)
        if cog is None:
            await interaction.response.send_message(
                "Vehicle review is unavailable right now.", ephemeral=True
            )
            return
        await cog.evidence_button(interaction, self.listing_id)


class ApproveVehicleButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"kat:vehicle:approve:(?P<listing_id>[0-9]+)",
):
    def __init__(self, listing_id: int):
        super().__init__(
            discord.ui.Button(
                label="Approve",
                emoji="✅",
                style=discord.ButtonStyle.success,
                custom_id=f"kat:vehicle:approve:{listing_id}",
            )
        )
        self.listing_id = int(listing_id)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["listing_id"]))

    async def callback(self, interaction: discord.Interaction):
        cog = interaction.client.get_cog("VehicleReview")
        if cog is None:
            await interaction.response.send_message(
                "Vehicle review is unavailable right now.", ephemeral=True
            )
            return
        await cog.approve_button(interaction, self.listing_id)


class RejectVehicleButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"kat:vehicle:reject:(?P<listing_id>[0-9]+)",
):
    def __init__(self, listing_id: int):
        super().__init__(
            discord.ui.Button(
                label="Reject",
                emoji="❌",
                style=discord.ButtonStyle.danger,
                custom_id=f"kat:vehicle:reject:{listing_id}",
            )
        )
        self.listing_id = int(listing_id)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["listing_id"]))

    async def callback(self, interaction: discord.Interaction):
        cog = interaction.client.get_cog("VehicleReview")
        if cog is None:
            await interaction.response.send_message(
                "Vehicle review is unavailable right now.", ephemeral=True
            )
            return
        await cog.reject_button(interaction, self.listing_id)


class EvidenceVehicleButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"kat:vehicle:evidence:(?P<listing_id>[0-9]+)",
):
    def __init__(self, listing_id: int):
        super().__init__(
            discord.ui.Button(
                label="View Evidence",
                emoji="🔒",
                style=discord.ButtonStyle.secondary,
                custom_id=f"kat:vehicle:evidence:{listing_id}",
            )
        )
        self.listing_id = int(listing_id)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["listing_id"]))

    async def callback(self, interaction: discord.Interaction):
        cog = interaction.client.get_cog("VehicleReview")
        if cog is None:
            await interaction.response.send_message(
                "Vehicle review is unavailable right now.", ephemeral=True
            )
            return
        await cog.evidence_button(interaction, self.listing_id)


class RejectVehicleModal(KATModal, title="Reject Vehicle Listing"):
    reason = discord.ui.TextInput(
        label="Rejection reason (sent to the seller)",
        style=discord.TextStyle.paragraph,
        required=True,
        min_length=3,
        max_length=500,
        placeholder="Example: Licence screenshot is unreadable. Please re-upload a clear image.",
    )

    def __init__(self, cog: "VehicleReview", listing_id: int):
        super().__init__(timeout=300)
        self.cog = cog
        self.listing_id = int(listing_id)

    async def on_submit(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        message = await self.cog.handle_decision(
            interaction,
            self.listing_id,
            DECISION_REJECTED,
            reason=str(self.reason.value),
        )
        await interaction.followup.send(message, ephemeral=True)


# ============================================================
# COG
# ============================================================

class VehicleReview(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        await self.register_pending_views()
        if not self._retry_loop.is_running():
            self._retry_loop.start()

    async def cog_unload(self):
        self._retry_loop.cancel()

    @tasks.loop(seconds=60)
    async def _retry_loop(self):
        """Retry due Discord actions (edits, deletes, seller DMs)."""
        try:
            await self.process_action_queue()
        except Exception:
            logger.exception("[KAT] Discord action retry loop failed.")

    @_retry_loop.before_loop
    async def _before_retry_loop(self):
        await self.bot.wait_until_ready()

    async def register_pending_views(self) -> int:
        """Re-register persistent buttons for every pending listing."""
        try:
            pending = await list_pending_reviews(get_pool())
        except Exception:
            logger.exception(
                "[KAT] Could not load pending vehicle reviews. "
                "Run: python -m kat_market.database.migrate"
            )
            return 0

        registered = 0
        for row in pending:
            try:
                message_id = int(row["review_message_id"])
                listing_id = int(row["id"])
            except (TypeError, ValueError, KeyError):
                continue
            self.bot.add_view(
                VehicleReviewView(listing_id),
                message_id=message_id,
            )
            registered += 1

        logger.info(
            "[KAT] Re-registered %s pending vehicle review view(s).",
            registered,
        )
        return registered

    # --------------------------------------------------------
    # Permissions
    # --------------------------------------------------------

    @staticmethod
    def _is_administrator(interaction: discord.Interaction) -> bool:
        guild = interaction.guild
        user = interaction.user
        if guild is None:
            return False
        if user.id == guild.owner_id:
            return True
        permissions = getattr(user, "guild_permissions", None)
        return bool(permissions and permissions.administrator)

    async def _can_review(self, interaction: discord.Interaction) -> bool:
        if interaction.guild_id is None:
            return False
        user = interaction.user
        # discord.Member has roles; a plain discord.User does not.
        role_ids = [
            role.id for role in (getattr(user, "roles", None) or [])
        ]
        try:
            pool = get_pool()
        except RuntimeError:
            logger.error("[KAT] Database pool is not initialised.")
            return False
        return await has_permission(
            pool,
            guild_id=interaction.guild_id,
            user_id=user.id,
            role_ids=role_ids,
            permission_key="VEHICLE_REVIEW",
            is_administrator=self._is_administrator(interaction),
        )

    # --------------------------------------------------------
    # /market_staff_setup
    # --------------------------------------------------------

    @app_commands.command(
        name="market_staff_setup",
        description="Configure which role can approve vehicle listings.",
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(
        role="Role allowed to approve, reject and view vehicle evidence."
    )
    async def market_staff_setup(
        self,
        interaction: discord.Interaction,
        role: discord.Role,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)

        if interaction.guild_id is None or not self._is_administrator(
            interaction
        ):
            await interaction.followup.send(
                "⛔ Only a server administrator can configure review staff.",
                ephemeral=True,
            )
            return

        if role.is_default():
            await interaction.followup.send(
                "⚠️ Choose a staff role, not @everyone. "
                "Ordinary members must never approve listings.",
                ephemeral=True,
            )
            return

        try:
            await configure_vehicle_review_role(
                get_pool(),
                guild_id=interaction.guild_id,
                role_id=role.id,
                actor_discord_id=interaction.user.id,
                display_name=role.name,
            )
        except Exception:
            logger.exception("[KAT] Vehicle review role setup failed.")
            await interaction.followup.send(
                "⚠️ Could not save the staff role. Make sure the "
                "migration has been run "
                "(`python -m kat_market.database.migrate`), then try again.",
                ephemeral=True,
            )
            return

        await interaction.followup.send(
            f"✅ {role.mention} (`{role.id}`) can now approve, reject "
            f"and view evidence for vehicle listings "
            f"(`{VEHICLE_REVIEW_PERMISSION}`).\n"
            "Administrators can always review. Everyone else is denied.",
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    # --------------------------------------------------------
    # /market_review_repost (recovery for a deleted review copy)
    # --------------------------------------------------------

    @app_commands.command(
        name="market_review_repost",
        description="Repost a vehicle listing staff review copy.",
    )
    @app_commands.guild_only()
    @app_commands.describe(listing_id="Vehicle listing ID, e.g. 12")
    async def market_review_repost(
        self,
        interaction: discord.Interaction,
        listing_id: int,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)

        if not await self._can_review(interaction):
            await interaction.followup.send(
                "⛔ Only vehicle review staff or administrators can do that.",
                ephemeral=True,
            )
            return

        try:
            listing = await get_listing(
                get_pool(),
                listing_id=listing_id,
                guild_id=interaction.guild_id,
            )
        except Exception:
            logger.exception("[KAT] Review repost lookup failed.")
            listing = None

        if listing is None:
            await interaction.followup.send(
                f"⚠️ Vehicle listing `#{listing_id}` was not found in this server.",
                ephemeral=True,
            )
            return

        if await self._repost_review_message(listing):
            await interaction.followup.send(
                f"✅ Staff review copy for listing `#{listing_id}` reposted.",
                ephemeral=True,
            )
        else:
            await interaction.followup.send(
                "⚠️ Could not repost the review copy. Check the review "
                "channel configured with `/market_setup` and the bot's "
                "permissions there.",
                ephemeral=True,
            )

    # --------------------------------------------------------
    # Button entry points
    # --------------------------------------------------------

    async def approve_button(
        self, interaction: discord.Interaction, listing_id: int
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        message = await self.handle_decision(
            interaction, listing_id, DECISION_APPROVED
        )
        await interaction.followup.send(message, ephemeral=True)

    async def reject_button(
        self, interaction: discord.Interaction, listing_id: int
    ):
        # A modal must be the first response, so permission is checked
        # before opening it -- and checked again on submit.
        if not await self._can_review(interaction):
            await interaction.response.send_message(
                "⛔ Only vehicle review staff or administrators can "
                "reject listings. An administrator can configure the "
                "staff role with `/market_staff_setup`.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(
            RejectVehicleModal(self, listing_id)
        )

    async def evidence_button(
        self, interaction: discord.Interaction, listing_id: int
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._can_review(interaction):
            await interaction.followup.send(
                "⛔ Only vehicle review staff or administrators can "
                "view licence evidence.",
                ephemeral=True,
            )
            return
        await self.send_evidence(interaction, listing_id)

    # --------------------------------------------------------
    # Decision orchestration
    # --------------------------------------------------------

    # --------------------------------------------------------
    # Durable Discord action queue
    # --------------------------------------------------------

    async def _enqueue_listing_actions(
        self,
        listing: Dict[str, Any],
        *,
        include_dm: bool,
        manual_retry: bool = False,
    ) -> None:
        """Queue Discord side effects for the listing's status.

        Dedupe keys make this idempotent: a DONE action (e.g. a
        delivered seller DM) is never queued again, while a FAILED
        one becomes due for retry. No decision is recorded here.
        """
        listing_id = int(listing["id"])
        guild_id = int(listing["guild_id"])
        status = _listing_status(listing)
        pool = get_pool()
        if status == DECISION_REJECTED:
            await enqueue_action(
                pool, guild_id=guild_id, listing_id=listing_id,
                action_type=ACTION_PUBLIC_DELETE,
                dedupe_key=f"vehicle:{listing_id}:public:REJECTED",
                manual_retry=manual_retry,
            )
        else:
            await enqueue_action(
                pool, guild_id=guild_id, listing_id=listing_id,
                action_type=ACTION_PUBLIC_UPDATE,
                dedupe_key=f"vehicle:{listing_id}:public:{status}",
                manual_retry=manual_retry,
            )
        await enqueue_action(
            pool, guild_id=guild_id, listing_id=listing_id,
            action_type=ACTION_REVIEW_UPDATE,
            dedupe_key=f"vehicle:{listing_id}:review:{status}",
            manual_retry=manual_retry,
        )
        if include_dm and status in {DECISION_APPROVED, DECISION_REJECTED}:
            await enqueue_action(
                pool, guild_id=guild_id, listing_id=listing_id,
                action_type=ACTION_SELLER_DM,
                dedupe_key=f"vehicle:{listing_id}:dm:{status}",
                payload={
                    "decision": status,
                    "reason": listing.get("rejection_reason"),
                },
                manual_retry=manual_retry,
            )

    async def process_action_queue(
        self,
        *,
        listing_id: Optional[int] = None,
        guild_id: Optional[int] = None,
        interaction: Optional[discord.Interaction] = None,
    ) -> Dict[str, bool]:
        """Process due queued actions; returns action_type -> success."""
        results: Dict[str, bool] = {}
        try:
            actions = await claim_due_actions(
                get_pool(), listing_id=listing_id, guild_id=guild_id
            )
        except Exception:
            logger.exception(
                "[KAT] Could not claim Discord actions. "
                "Run: python -m kat_market.database.migrate"
            )
            return results
        for action in actions:
            action_type = action["action_type"]
            ok = False
            delivery_message_id = None
            error = "action failed"
            try:
                listing = await get_listing(
                    get_pool(),
                    listing_id=int(action["listing_id"]),
                    guild_id=int(action["guild_id"]),
                )
                if listing is None:
                    error = "listing not found in guild"
                elif action_type == ACTION_PUBLIC_UPDATE:
                    ok = await self._update_public_message(listing)
                elif action_type == ACTION_PUBLIC_DELETE:
                    ok = await self._delete_public_message(listing)
                elif action_type == ACTION_REVIEW_UPDATE:
                    ok = await self._update_review_message(
                        interaction, listing
                    )
                elif action_type == ACTION_SELLER_DM:
                    payload = action.get("payload") or {}
                    if isinstance(payload, str):
                        import json as _json
                        payload = _json.loads(payload)
                    delivery_message_id = await self._notify_seller(
                        listing,
                        payload.get("decision")
                        or _listing_status(listing),
                        payload.get("reason")
                        or listing.get("rejection_reason"),
                    )
                    ok = delivery_message_id is not None
                else:
                    error = f"unknown action {action_type}"
            except Exception as exc:  # keep queue moving
                logger.exception(
                    "[KAT] Discord action %s failed.", action_type
                )
                error = type(exc).__name__
            results[action_type] = ok
            try:
                if ok:
                    await mark_action_done(
                        get_pool(),
                        action_id=int(action["id"]),
                        delivery_message_id=delivery_message_id,
                    )
                else:
                    await mark_action_failed(
                        get_pool(),
                        action_id=int(action["id"]),
                        attempts=int(action.get("attempts") or 1),
                        error=error,
                    )
            except Exception:
                logger.exception(
                    "[KAT] Could not update Discord action state."
                )
        return results

    @app_commands.command(
        name="market_reconcile",
        description="Retry/repair Discord messages for a vehicle listing.",
    )
    @app_commands.guild_only()
    @app_commands.describe(listing_id="Vehicle listing ID, e.g. 12")
    async def market_reconcile(
        self,
        interaction: discord.Interaction,
        listing_id: int,
    ):
        """Staff reconciliation: repair Discord state, no new decision."""
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._can_review(interaction):
            await interaction.followup.send(
                "⛔ Only vehicle review staff or administrators can "
                "reconcile listings.",
                ephemeral=True,
            )
            return
        try:
            listing = await get_listing(
                get_pool(),
                listing_id=listing_id,
                guild_id=interaction.guild_id,
            )
        except Exception:
            logger.exception("[KAT] Reconcile lookup failed.")
            listing = None
        if listing is None:
            await interaction.followup.send(
                f"⚠️ Vehicle listing `#{listing_id}` was not found "
                "in this server.",
                ephemeral=True,
            )
            return
        try:
            await self._enqueue_listing_actions(
                listing, include_dm=True, manual_retry=True
            )
            await self.process_action_queue(
                listing_id=listing_id,
                guild_id=interaction.guild_id,
                interaction=interaction,
            )
            actions = await list_listing_actions(
                get_pool(),
                listing_id=listing_id,
                guild_id=interaction.guild_id,
            )
        except Exception:
            logger.exception("[KAT] Reconcile failed for %s.", listing_id)
            await interaction.followup.send(
                "⚠️ Reconciliation could not run. Make sure the "
                "migration has been run "
                "(`python -m kat_market.database.migrate`).",
                ephemeral=True,
            )
            return
        lines = [
            f"🔧 Listing `#{listing_id}` is "
            f"**{_listing_status(listing)}**. Discord actions:"
        ]
        for action in actions:
            lines.append(
                f"• `{action['action_type']}` — {action['status']}"
                f" (attempts: {action['attempts']}, "
                f"total: {action.get('total_attempts', action['attempts'])})"
            )
        lines.append(
            "No new decision was recorded. Failed actions retry "
            "automatically with backoff."
        )
        await interaction.followup.send(
            "\n".join(lines), ephemeral=True
        )

    async def handle_decision(
        self,
        interaction: discord.Interaction,
        listing_id: int,
        decision: str,
        reason: Optional[str] = None,
    ) -> str:
        """Decide in the database first, then reconcile Discord.

        Assumes the interaction has already been deferred (or is a
        modal submit that deferred). Returns the staff-facing message.
        """
        try:
            validate_decision(decision, reason)
        except ValueError as error:
            return f"⚠️ {error}"

        if interaction.guild_id is None:
            return "⚠️ Vehicle review must happen inside a server."

        if not await self._can_review(interaction):
            return (
                "⛔ Only vehicle review staff or administrators can "
                "decide listings. An administrator can configure the "
                "staff role with `/market_staff_setup`."
            )

        try:
            outcome = await decide_listing(
                get_pool(),
                listing_id=listing_id,
                guild_id=interaction.guild_id,
                reviewer_discord_id=interaction.user.id,
                decision=decision,
                reason=reason,
            )
        except Exception:
            logger.exception(
                "[KAT] Vehicle listing %s decision failed in database.",
                listing_id,
            )
            return (
                "⚠️ The decision could not be saved, so the listing "
                "is unchanged. Check the Neon connection and that the "
                "migration has been run, then try again."
            )

        if outcome.outcome == "not_found" or outcome.listing is None:
            return f"⚠️ Vehicle listing `#{listing_id}` was not found."

        listing = outcome.listing
        status = _listing_status(listing)
        warnings = []

        # Queue Discord side effects durably, then process them now.
        # Failures stay queued and retry with backoff; a delivered
        # seller DM is never sent twice (dedupe key), and retrying
        # never records another decision.
        try:
            await self._enqueue_listing_actions(
                listing, include_dm=outcome.decided_now
            )
            results = await self.process_action_queue(
                listing_id=listing_id,
                guild_id=interaction.guild_id,
                interaction=interaction,
            )
        except Exception:
            logger.exception(
                "[KAT] Could not queue Discord actions for %s.",
                listing_id,
            )
            results = {}
            warnings.append(
                "Discord updates could not be queued; run the "
                "migration, then `/market_reconcile`"
            )
        if results.get(ACTION_PUBLIC_UPDATE) is False:
            warnings.append(
                "the public listing could not be updated yet "
                "(queued for retry)"
            )
        if results.get(ACTION_PUBLIC_DELETE) is False:
            warnings.append(
                "the public listing could not be removed yet "
                "(queued for retry)"
            )
        if results.get(ACTION_REVIEW_UPDATE) is False:
            warnings.append(
                "the staff review copy could not be updated yet "
                "(queued for retry)"
            )
        if results.get(ACTION_SELLER_DM) is False:
            warnings.append(
                "the seller DM could not be delivered yet "
                "(queued for retry; their DMs may be closed)"
            )

        if outcome.decided_now and status == DECISION_APPROVED:
            try:
                from kat_market.services.partner_staff import (
                    queue_partner_feed,
                )
                await queue_partner_feed(
                    get_pool(), feed_category="VEHICLE_INFO",
                    source_type="VEHICLE_LISTING",
                    source_id=listing["id"],
                    exclude_guild_id=int(listing["guild_id"]))
            except Exception:
                pass
            catalogue_cog = self.bot.get_cog("Catalogue")
            notify = getattr(
                catalogue_cog, "notify_wishlist_matches", None)
            if notify is not None:
                import inspect
                if inspect.iscoroutinefunction(notify):
                    await notify(listing)

        if outcome.outcome == "already_decided":
            message = (
                f"ℹ️ Listing `#{listing_id}` was already **{status}**. "
                "No second decision was recorded."
            )
        else:
            if decision == DECISION_APPROVED:
                message = (
                    f"✅ Listing `#{listing_id}` approved. "
                    "The public listing now shows **VERIFIED LISTING**."
                )
            else:
                message = (
                    f"❌ Listing `#{listing_id}` rejected and removed "
                    "from the public channel. Listing details and "
                    "evidence are preserved for staff."
                )

        if warnings:
            message += (
                "\n⚠️ Decision saved, but "
                + "; ".join(warnings)
                + "."
            )
        return message

    # --------------------------------------------------------
    # Evidence
    # --------------------------------------------------------

    async def send_evidence(
        self, interaction: discord.Interaction, listing_id: int
    ):
        """Send both screenshots ephemerally to authorised staff."""
        # Server-scope first: a listing from another server is
        # indistinguishable from a missing listing here.
        try:
            listing = await get_listing(
                get_pool(),
                listing_id=listing_id,
                guild_id=interaction.guild_id,
            )
        except Exception:
            logger.exception(
                "[KAT] Evidence listing lookup failed for %s.", listing_id
            )
            listing = None
        if listing is None:
            await interaction.followup.send(
                f"⚠️ Vehicle listing `#{listing_id}` was not found "
                "in this server.",
                ephemeral=True,
            )
            return
        try:
            images = await get_listing_images(
                get_pool(),
                listing_id=listing_id,
                guild_id=interaction.guild_id,
            )
        except Exception:
            logger.exception(
                "[KAT] Evidence lookup failed for listing %s.", listing_id
            )
            images = []

        by_type = {row.get("image_type"): row for row in images}
        wanted = [
            ("CAR_SCREENSHOT", "car"),
            ("LICENSE_SCREENSHOT", "licence"),
        ]

        downloads = []
        labels = []
        for image_type, label in wanted:
            row = by_type.get(image_type)
            if row and row.get("object_key"):
                downloads.append(download_object(row["object_key"]))
                labels.append((label, row))

        results = (
            await asyncio.gather(*downloads, return_exceptions=True)
            if downloads
            else []
        )

        files = []
        missing = []
        found_labels = set()
        for (label, row), result in zip(labels, results):
            if isinstance(result, BaseException) or not result:
                logger.error(
                    "[KAT] Evidence download failed for listing %s (%s): %s",
                    listing_id,
                    label,
                    type(result).__name__
                    if isinstance(result, BaseException)
                    else "empty object",
                )
                missing.append(label)
                continue
            extension = self._image_extension(row)
            files.append(
                discord.File(
                    BytesIO(result),
                    filename=f"{label}.{extension}",
                )
            )
            found_labels.add(label)

        for _image_type, label in wanted:
            if label not in found_labels and label not in missing:
                missing.append(label)

        if not files:
            await interaction.followup.send(
                f"⚠️ Evidence for listing `#{listing_id}` could not be "
                "retrieved from private storage. The listing record is "
                "unchanged; check Neon Object Storage and try again.",
                ephemeral=True,
            )
            return

        content = (
            f"🔒 Private evidence for vehicle listing `#{listing_id}` "
            "(car screenshot first, vehicle licence second). "
            "Staff only -- do not share the licence publicly."
        )
        if missing:
            content += (
                f"\n⚠️ Could not retrieve: {', '.join(missing)} screenshot."
            )
        await interaction.followup.send(
            content,
            files=files,
            ephemeral=True,
        )

    @staticmethod
    def _image_extension(image_row: Dict[str, Any]) -> str:
        content_type = str(image_row.get("content_type") or "")
        if content_type == "image/png":
            return "png"
        if content_type == "image/webp":
            return "webp"
        if content_type == "image/jpeg":
            return "jpg"
        object_key = str(image_row.get("object_key") or "")
        suffix = object_key.rsplit(".", 1)[-1].lower()
        return suffix if suffix in {"png", "jpg", "jpeg", "webp"} else "png"

    async def _download_listing_image(
        self, listing: Dict[str, Any], image_type: str
    ) -> Optional[Tuple[bytes, str]]:
        """Return (bytes, filename) for one stored image, or None."""
        listing_id = int(listing["id"])
        try:
            images = await get_listing_images(
                get_pool(),
                listing_id=listing_id,
                guild_id=int(listing["guild_id"]),
            )
            for row in images:
                if row.get("image_type") == image_type and row.get(
                    "object_key"
                ):
                    data = await download_object(row["object_key"])
                    label = (
                        "car"
                        if image_type == "CAR_SCREENSHOT"
                        else "licence"
                    )
                    return data, f"{label}.{self._image_extension(row)}"
        except Exception:
            logger.exception(
                "[KAT] Stored image download failed for listing %s.",
                listing_id,
            )
        return None

    # --------------------------------------------------------
    # Discord message reconciliation
    # --------------------------------------------------------

    async def _resolve_channel(
        self, guild_id: Any, channel_id: Any
    ) -> Optional[discord.TextChannel]:
        if not channel_id:
            return None
        try:
            channel_id_int = int(channel_id)
        except (TypeError, ValueError):
            return None

        guild = None
        try:
            guild = self.bot.get_guild(int(guild_id))
        except (TypeError, ValueError):
            guild = None

        channel = None
        if guild is not None:
            channel = guild.get_channel(channel_id_int)
            if channel is None:
                try:
                    channel = await guild.fetch_channel(channel_id_int)
                except discord.HTTPException:
                    channel = None
        if channel is None:
            channel = self.bot.get_channel(channel_id_int)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(channel_id_int)
            except discord.HTTPException:
                return None
        return channel if isinstance(channel, discord.TextChannel) else None

    async def _fetch_message(
        self, channel: discord.TextChannel, message_id: Any
    ) -> Tuple[Optional[discord.Message], bool]:
        """Return (message, was_deleted)."""
        if not message_id:
            return None, True
        try:
            return await channel.fetch_message(int(message_id)), False
        except discord.NotFound:
            return None, True
        except (discord.HTTPException, TypeError, ValueError):
            logger.exception("[KAT] Could not fetch a listing message.")
            return None, False

    async def _update_public_message(
        self, listing: Dict[str, Any]
    ) -> bool:
        channel = await self._resolve_channel(
            listing.get("guild_id"), listing.get("public_channel_id")
        )
        if channel is None:
            # Fall back to the configured listings channel.
            try:
                binding = await get_channel_binding(
                    get_pool(),
                    guild_id=int(listing["guild_id"]),
                    channel_key="VEHICLE_LISTINGS",
                )
            except Exception:
                binding = None
            channel = await self._resolve_channel(
                listing.get("guild_id"), binding
            )
        if channel is None:
            logger.error(
                "[KAT] Public channel unavailable for listing %s.",
                listing.get("id"),
            )
            return False

        message, deleted = await self._fetch_message(
            channel, listing.get("public_message_id")
        )

        if message is not None:
            image_filename = (
                message.attachments[0].filename
                if message.attachments
                else None
            )
            try:
                await message.edit(
                    embed=build_public_embed(listing, image_filename),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                return True
            except discord.NotFound:
                deleted = True
            except discord.HTTPException:
                logger.exception(
                    "[KAT] Public listing edit failed for %s.",
                    listing.get("id"),
                )
                return False

        if not deleted:
            return False

        # Public post was deleted: repost the verified listing with
        # the car screenshot only, then store the new message ID.
        downloaded = await self._download_listing_image(
            listing, "CAR_SCREENSHOT"
        )
        try:
            if downloaded:
                data, filename = downloaded
                new_message = await channel.send(
                    content=f"Vehicle listing — **#{listing['id']}**",
                    embed=build_public_embed(listing, filename),
                    file=discord.File(BytesIO(data), filename=filename),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            else:
                new_message = await channel.send(
                    content=f"Vehicle listing — **#{listing['id']}**",
                    embed=build_public_embed(listing),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
        except discord.HTTPException:
            logger.exception(
                "[KAT] Public listing repost failed for %s.",
                listing.get("id"),
            )
            return False

        try:
            await record_message_ids(
                get_pool(),
                listing_id=int(listing["id"]),
                guild_id=int(listing["guild_id"]),
                public_channel_id=channel.id,
                public_message_id=new_message.id,
            )
        except Exception:
            logger.exception(
                "[KAT] Could not store reposted public message ID."
            )
        return True

    async def _delete_public_message(
        self, listing: Dict[str, Any]
    ) -> bool:
        if not listing.get("public_message_id"):
            return True
        channel = await self._resolve_channel(
            listing.get("guild_id"), listing.get("public_channel_id")
        )
        if channel is None:
            logger.error(
                "[KAT] Public channel unavailable for listing %s.",
                listing.get("id"),
            )
            return False
        message, deleted = await self._fetch_message(
            channel, listing.get("public_message_id")
        )
        if deleted or message is None:
            return deleted
        try:
            await message.delete()
            return True
        except discord.NotFound:
            return True
        except discord.HTTPException:
            logger.exception(
                "[KAT] Public listing delete failed for %s.",
                listing.get("id"),
            )
            return False

    async def _update_review_message(
        self,
        interaction: Optional[discord.Interaction],
        listing: Dict[str, Any],
    ) -> bool:
        disabled_view = VehicleReviewView(
            int(listing["id"]), disabled=True
        )

        message = interaction.message if interaction is not None else None
        if message is not None:
            image_filename = (
                message.attachments[0].filename
                if getattr(message, "attachments", None)
                else None
            )
            try:
                await message.edit(
                    embed=build_review_embed(listing, image_filename),
                    view=disabled_view,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                return True
            except discord.NotFound:
                return await self._repost_review_message(listing)
            except discord.HTTPException:
                logger.exception(
                    "[KAT] Review message edit failed for %s.",
                    listing.get("id"),
                )
                return False

        channel = await self._resolve_channel(
            listing.get("guild_id"), listing.get("review_channel_id")
        )
        if channel is not None:
            stored, deleted = await self._fetch_message(
                channel, listing.get("review_message_id")
            )
            if stored is not None:
                image_filename = (
                    stored.attachments[0].filename
                    if stored.attachments
                    else None
                )
                try:
                    await stored.edit(
                        embed=build_review_embed(listing, image_filename),
                        view=disabled_view,
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                    return True
                except discord.NotFound:
                    deleted = True
                except discord.HTTPException:
                    logger.exception(
                        "[KAT] Review message edit failed for %s.",
                        listing.get("id"),
                    )
                    return False
            if not deleted:
                return False

        return await self._repost_review_message(listing)

    async def _repost_review_message(
        self, listing: Dict[str, Any]
    ) -> bool:
        channel = await self._resolve_channel(
            listing.get("guild_id"), listing.get("review_channel_id")
        )
        if channel is None:
            try:
                binding = await get_channel_binding(
                    get_pool(),
                    guild_id=int(listing["guild_id"]),
                    channel_key="VEHICLE_REVIEW",
                )
            except Exception:
                binding = None
            channel = await self._resolve_channel(
                listing.get("guild_id"), binding
            )
        if channel is None:
            logger.error(
                "[KAT] Review channel unavailable for listing %s.",
                listing.get("id"),
            )
            return False

        # Idempotent recovery: if the stored review copy still
        # exists, edit it in place instead of posting a duplicate.
        existing, deleted = await self._fetch_message(
            channel, listing.get("review_message_id")
        )
        if existing is not None:
            image_filename = (
                existing.attachments[0].filename
                if existing.attachments
                else None
            )
            try:
                await existing.edit(
                    embed=build_review_embed(listing, image_filename),
                    view=VehicleReviewView(
                        int(listing["id"]),
                        disabled=_listing_status(listing) != "PENDING",
                    ),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                return True
            except discord.NotFound:
                pass  # fall through and repost
            except discord.HTTPException:
                logger.exception(
                    "[KAT] Review copy edit failed for %s.",
                    listing.get("id"),
                )
                return False
        elif not deleted:
            return False

        car = await self._download_listing_image(
            listing, "CAR_SCREENSHOT"
        )
        licence = await self._download_listing_image(
            listing, "LICENSE_SCREENSHOT"
        )
        files = []
        image_filename = None
        if car:
            files.append(
                discord.File(BytesIO(car[0]), filename=car[1])
            )
            image_filename = car[1]
        if licence:
            files.append(
                discord.File(BytesIO(licence[0]), filename=licence[1])
            )

        disabled = _listing_status(listing) != "PENDING"
        try:
            message = await channel.send(
                content=(
                    "Staff approval copy — vehicle listing "
                    f"**#{listing['id']}**"
                ),
                embed=build_review_embed(listing, image_filename),
                files=files,
                view=VehicleReviewView(
                    int(listing["id"]), disabled=disabled
                ),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            logger.exception(
                "[KAT] Review copy repost failed for %s.",
                listing.get("id"),
            )
            return False

        try:
            await record_message_ids(
                get_pool(),
                listing_id=int(listing["id"]),
                guild_id=int(listing["guild_id"]),
                review_channel_id=channel.id,
                review_message_id=message.id,
            )
        except Exception:
            logger.exception(
                "[KAT] Could not store reposted review message ID."
            )
        return True

    async def _notify_seller(
        self,
        listing: Dict[str, Any],
        decision: str,
        reason: Optional[str],
    ) -> Optional[int]:
        """DM the seller; return the DM message ID or None.

        At-least-once delivery: dedupe prevents normal duplicates,
        but a crash after Discord accepts the DM and before the
        queue row is marked DONE can repeat it once on retry.
        """
        seller_id = listing.get("seller_discord_id")
        try:
            seller_id_int = int(seller_id)
        except (TypeError, ValueError):
            return None

        user = self.bot.get_user(seller_id_int)
        if user is None:
            try:
                user = await self.bot.fetch_user(seller_id_int)
            except discord.HTTPException:
                logger.warning(
                    "[KAT] Could not fetch seller for listing %s DM.",
                    listing.get("id"),
                )
                return None

        if decision == DECISION_APPROVED:
            text = (
                f"✅ Your vehicle listing **#{listing['id']}** "
                f"({listing.get('car_name', 'vehicle')}) has been "
                "**approved and verified** by KAT Market staff."
            )
        else:
            text = (
                f"❌ Your vehicle listing **#{listing['id']}** "
                f"({listing.get('car_name', 'vehicle')}) was "
                "**rejected** by KAT Market staff.\n"
                f"**Reason:** {reason}\n"
                "Fix the issue and submit a new listing when ready."
            )

        try:
            message = await user.send(text)
            try:
                return int(message.id)
            except (TypeError, ValueError):
                return 0
        except discord.HTTPException:
            logger.warning(
                "[KAT] Seller DM failed for listing %s.",
                listing.get("id"),
            )
            return None


async def setup(bot: commands.Bot):
    await bot.add_cog(VehicleReview(bot))
    bot.add_dynamic_items(
        ApproveVehicleButton,
        RejectVehicleButton,
        EvidenceVehicleButton,
    )
