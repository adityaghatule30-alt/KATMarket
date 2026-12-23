import asyncio
import logging
import time
import uuid
from io import BytesIO

import discord
from discord import app_commands
from discord.ext import commands

from kat_market.database.connection import get_pool
from kat_market.cogs.vehicle_review import (
    VehicleReviewView,
    build_public_embed,
    build_review_embed,
)
from kat_market.services.discord_actions import (
    ACTION_PUBLIC_UPDATE,
    ACTION_REVIEW_UPDATE,
    enqueue_action,
)
from kat_market.services.catalogue import get_or_create_catalogue
from kat_market.services.vehicle_reviews import (
    check_submission_limits,
    create_vehicle_listing_atomic,
    record_message_ids,
)
from kat_market.services.object_storage import (
    BUCKET_NAME,
    upload_object,
    delete_object,
)
from kat_market.utils.interactions import (
    KATModal, KATView, safe_defer)

logger = logging.getLogger(__name__)

MAX_IMAGE_SIZE = 8 * 1024 * 1024
ALLOWED_IMAGE_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
}


# ============================================================
# IMAGE VALIDATION
# ============================================================

def identify_image(data: bytes) -> tuple[str, str]:
    """Return (content_type, extension) after checking image signatures."""

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"

    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"

    if (
        len(data) >= 12
        and data[:4] == b"RIFF"
        and data[8:12] == b"WEBP"
    ):
        return "image/webp", "webp"

    raise ValueError("Only PNG, JPG, and WEBP images are accepted.")


async def read_uploaded_image(
    attachment: discord.Attachment,
) -> tuple[bytes, str, str]:
    """Read an upload and validate its real file signature and size."""

    if attachment.size > MAX_IMAGE_SIZE:
        raise ValueError("Each image must be 8 MB or smaller.")

    data = await attachment.read()

    if not data or len(data) > MAX_IMAGE_SIZE:
        raise ValueError("The uploaded image is empty or too large.")

    content_type, extension = identify_image(data)
    return data, content_type, extension


async def resolve_text_channel(
    guild: discord.Guild,
    channel_id: str,
) -> discord.TextChannel:
    """Resolve a configured channel and ensure it is a text channel."""

    channel = guild.get_channel(int(channel_id))

    if channel is None:
        try:
            channel = await guild.fetch_channel(int(channel_id))
        except (discord.NotFound, discord.Forbidden,
                discord.HTTPException):
            channel = None
    if channel is None:
        # Stale binding (channel deleted): find by known names.
        for wanted in ("cars", "vehicle-market",
                       "kat-announcements", "marketplace"):
            for candidate in guild.channels:
                if candidate.name == wanted or \
                        candidate.name.endswith("・" + wanted):
                    channel = candidate
                    break
            if channel is not None:
                break
    if channel is None:
        raise ValueError(
            "⚠️ Your listing information has been saved, "
            "but KAT couldn't publish it because the "
            "marketplace channel is unavailable. Please "
            "contact a server administrator to run "
            "/market repair, then retry.")
    ch_guild = getattr(channel, "guild_id", None)
    if ch_guild is None and getattr(channel, "guild", None):
        ch_guild = channel.guild.id
    if ch_guild is not None and ch_guild != guild.id:
        raise ValueError(
            "Configured channel belongs to another server. "
            "An admin must run /market repair.")
    if not isinstance(channel, (discord.TextChannel,
                                discord.ForumChannel)):
        raise ValueError(
            "A configured marketplace channel is not a "
            "text/forum channel.")
    return channel


async def send_to_channel(channel, **kwargs):
    """Send to text channel, or create forum thread."""
    if isinstance(channel, discord.ForumChannel):
        name = (kwargs.pop("content", None) or
                "KAT Market listing")[:100]
        thread = await channel.create_thread(
            name=name, **kwargs)
        return thread.message
    return await channel.send(**kwargs)


# ============================================================
# STEP 1 — VEHICLE DETAILS MODAL
# ============================================================

def parse_vehicle_details(
    car_name: str,
    state_price: str,
    selling_price: str,
    owners: str,
) -> tuple[str, int, int, int]:
    """Validate vehicle form values against the Neon schema.

    ``vehicle_listings.number_of_owners`` is SMALLINT with
    ``CHECK (number_of_owners >= 1)`` in production, so 0 previous
    owners is rejected here with a clear message instead of failing
    later when Neon saves the listing. The database constraint is
    preserved unchanged.
    """
    cleaned_name = car_name.strip()
    parsed_state_price = int(state_price.replace(",", "").strip())
    parsed_selling_price = int(selling_price.replace(",", "").strip())
    parsed_owners = int(owners.strip())

    if not cleaned_name:
        raise ValueError("Please enter a car name.")
    if parsed_state_price <= 0 or parsed_selling_price <= 0:
        raise ValueError("State price and selling price must be positive numbers.")
    if parsed_owners < 1:
        raise ValueError(
            "Number of previous owners must be at least 1."
        )
    if parsed_owners > 32767:
        raise ValueError(
            "Number of previous owners must be 32767 or fewer."
        )
    return (
        cleaned_name,
        parsed_state_price,
        parsed_selling_price,
        parsed_owners,
    )


class VehicleModal(KATModal, title="Vehicle Details"):

    def __init__(self):
        super().__init__(timeout=300)

        self.car_name = discord.ui.TextInput(
            label="Car Name",
            placeholder="Enter the vehicle name",
            max_length=100,
        )

        self.state_price = discord.ui.TextInput(
            label="State Price",
            placeholder="Example: 1000000",
            max_length=15,
        )

        self.selling_price = discord.ui.TextInput(
            label="Selling Price",
            placeholder="Your asking price",
            max_length=15,
        )

        self.owners = discord.ui.TextInput(
            label="Number of Previous Owners",
            placeholder="At least 1, example: 2",
            max_length=5,
        )

        self.add_item(self.car_name)
        self.add_item(self.state_price)
        self.add_item(self.selling_price)
        self.add_item(self.owners)

    async def on_submit(self, interaction: discord.Interaction):

        try:
            car_name, state_price, selling_price, owners = (
                parse_vehicle_details(
                    self.car_name.value,
                    self.state_price.value,
                    self.selling_price.value,
                    self.owners.value,
                )
            )

        except ValueError as error:
            message = str(error)
            if "invalid literal" in message:
                message = (
                    "Please enter a car name and valid positive "
                    "numbers. Previous owners must be at least 1."
                )
            await interaction.response.send_message(
                message,
                ephemeral=True,
            )
            return

        if interaction.guild is None or interaction.guild_id is None:
            await interaction.response.send_message(
                "Vehicle submissions must be made inside a server.",
                ephemeral=True,
            )
            return

        prompt = VehicleEvidencePromptView(
            guild_id=interaction.guild_id,
            seller_id=interaction.user.id,
            car_name=car_name,
            state_price=state_price,
            selling_price=selling_price,
            owners=owners,
            submission_channel_id=interaction.channel_id,
        )

        await interaction.response.send_message(
            "**Vehicle details saved for this submission.**\n\n"
            "Next, upload these two required images:\n"
            "1. A screenshot of the car.\n"
            "2. A screenshot of the vehicle licence.\n\n"
            "Press the button below to open the upload form.",
            view=prompt,
            ephemeral=True,
        )


# ============================================================
# BUTTON BETWEEN THE TWO MODALS
# ============================================================

class VehicleEvidencePromptView(KATView):

    def __init__(
        self,
        guild_id: int,
        seller_id: int,
        car_name: str,
        state_price: int,
        selling_price: int,
        owners: int,
        submission_channel_id: int | None,
    ):
        super().__init__(timeout=300)

        self.guild_id = guild_id
        self.seller_id = seller_id
        self.car_name = car_name
        self.state_price = state_price
        self.selling_price = selling_price
        self.owners = owners
        self.submission_channel_id = submission_channel_id

    @discord.ui.button(
        label="Upload Car & Licence Images",
        emoji="📷",
        style=discord.ButtonStyle.success,
    )
    async def upload(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ):
        if interaction.user.id != self.seller_id:
            await interaction.response.send_message(
                "This upload form belongs to another member.",
                ephemeral=True,
            )
            return

        if interaction.guild_id != self.guild_id:
            await interaction.response.send_message(
                "Please continue this submission in the original server.",
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(
            VehicleEvidenceModal(
                guild_id=self.guild_id,
                seller_id=self.seller_id,
                car_name=self.car_name,
                state_price=self.state_price,
                selling_price=self.selling_price,
                owners=self.owners,
                submission_channel_id=self.submission_channel_id,
            )
        )


# ============================================================
# STEP 2 — SCREENSHOTS, STORAGE, DATABASE, AND DUAL POSTING
# ============================================================

class VehicleEvidenceModal(KATModal):

    def __init__(
        self,
        guild_id: int,
        seller_id: int,
        car_name: str,
        state_price: int,
        selling_price: int,
        owners: int,
        submission_channel_id: int | None,
    ):
        super().__init__(
            title="Upload Vehicle Evidence",
            timeout=300,
        )

        self.guild_id = guild_id
        self.seller_id = seller_id
        self.car_name = car_name
        self.state_price = state_price
        self.selling_price = selling_price
        self.owners = owners
        self.submission_channel_id = submission_channel_id

        self.car_upload = discord.ui.FileUpload(
            required=True,
            min_values=1,
            max_values=1,
        )
        self.licence_upload = discord.ui.FileUpload(
            required=True,
            min_values=1,
            max_values=1,
        )

        self.add_item(
            discord.ui.Label(
                text="Car Screenshot",
                description="This image will appear in the public listing.",
                component=self.car_upload,
            )
        )
        self.add_item(
            discord.ui.Label(
                text="Vehicle Licence Screenshot",
                description="Private evidence for staff approval only.",
                component=self.licence_upload,
            )
        )

    async def on_submit(self, interaction: discord.Interaction):
        await safe_defer(interaction, 
            ephemeral=True,
            thinking=True,
        )

        started_at = time.perf_counter()
        progress_message = await interaction.followup.send(
            "📥 Upload received. Checking both screenshots…",
            ephemeral=True,
            wait=True,
        )

        async def update_progress(message: str):
            try:
                await progress_message.edit(content=message)
            except discord.HTTPException:
                logger.debug("[KAT] Could not update upload progress message.")

        uploaded_keys: list[str] = []
        database_saved = False
        listing_id = None
        review_message = None
        public_message = None

        try:
            guild = interaction.guild
            if guild is None or guild.id != self.guild_id:
                raise ValueError("The original server could not be verified.")

            if interaction.user.id != self.seller_id:
                raise ValueError("The submitting member could not be verified.")

            car_files = self.car_upload.values or []
            licence_files = self.licence_upload.values or []

            if len(car_files) != 1 or len(licence_files) != 1:
                raise ValueError("Both required screenshots must be uploaded.")

            car_result, licence_result = await asyncio.gather(
                read_uploaded_image(car_files[0]),
                read_uploaded_image(licence_files[0]),
            )
            car_data, car_content_type, car_extension = car_result
            licence_data, licence_content_type, licence_extension = licence_result

            await update_progress(
                "✅ Screenshots checked. Uploading both images to secure storage…"
            )

            pool = get_pool()
            guild_id = str(guild.id)
            seller_id = str(interaction.user.id)

            # Verify this server is registered and currently allowed.
            # Main server + ACTIVE partners auto-authorise (V72).
            from kat_market.services.permissions import (
                is_main_server)
            async with pool.acquire() as connection:
                partner_status = await connection.fetchval(
                    "SELECT status FROM partner_configurations "
                    "WHERE guild_id=$1", guild_id)
                if is_main_server(guild_id) or \
                        partner_status == "ACTIVE":
                    await connection.execute(
                        "UPDATE connected_servers SET "
                        "server_status='ACTIVE', updated_at=NOW() "
                        "WHERE guild_id=$1", guild_id)
                    await connection.execute(
                        "UPDATE server_access_control SET "
                        "access_status='ACTIVE' WHERE guild_id=$1",
                        guild_id)
                server = await connection.fetchrow(
                    """
                    SELECT
                        s.server_status,
                        COALESCE(a.access_status, 'UNKNOWN') AS access_status
                    FROM connected_servers AS s
                    LEFT JOIN server_access_control AS a
                        ON a.guild_id = s.guild_id
                    WHERE s.guild_id = $1
                    """,
                    guild_id,
                )

                if (
                    server is None
                    or server["server_status"] != "ACTIVE"
                    or server["access_status"] != "ACTIVE"
                ):
                    raise ValueError(
                        "This server is not currently authorised to submit listings."
                    )

                binding_rows = await connection.fetch(
                    """
                    SELECT channel_key, discord_channel_id
                    FROM server_channel_bindings
                    WHERE guild_id = $1
                      AND channel_key IN (
                          'VEHICLE_REVIEW',
                          'VEHICLE_LISTINGS'
                      )
                    """,
                    guild_id,
                )

            channels = {
                row["channel_key"]: row["discord_channel_id"]
                for row in binding_rows
            }
            review_channel_id = channels.get("VEHICLE_REVIEW")
            listings_channel_id = channels.get("VEHICLE_LISTINGS")

            if not listings_channel_id:
                raise ValueError(
                    "Marketplace channels are not configured. "
                    "An administrator must run /set channels first."
                )

            listings_channel = await resolve_text_channel(
                guild, listings_channel_id)
            # Central Admin routing (V20): if configured, review
            # card goes to the central Admin Server; publication
            # stays in this guild's listings channel.
            review_channel = None
            try:
                from kat_market.services import central_admin
                route = await central_admin.resolve_review_channel(
                    pool, category="CARS")
                if route and route.get("channel_id"):
                    admin_guild = interaction.client.get_guild(
                        route["admin_guild_id"])
                    if admin_guild is not None:
                        review_channel = await resolve_text_channel(
                            admin_guild, str(route["channel_id"]))
            except Exception:
                review_channel = None
            if review_channel is None:
                if not review_channel_id:
                    raise ValueError(
                        "No review channel configured locally or "
                        "centrally. Run /set channels or configure "
                        "the central Admin Server.")
                review_channel = await resolve_text_channel(
                    guild, review_channel_id)

            # Channel privacy and permissions are managed manually in Discord.

            # Cooldown, pending cap and duplicate prevention run
            # before any storage upload, so blocked submissions
            # never create orphan evidence objects.
            block_reason = await check_submission_limits(
                pool,
                guild_id=guild.id,
                seller_discord_id=interaction.user.id,
                car_name=self.car_name,
                asking_price=self.selling_price,
            )
            if block_reason:
                raise ValueError(block_reason)

            # Upload both images to the private Neon bucket.
            submission_key = uuid.uuid4().hex
            car_key = (
                f"vehicles/{guild_id}/{submission_key}/car.{car_extension}"
            )
            licence_key = (
                f"vehicles/{guild_id}/{submission_key}/licence.{licence_extension}"
            )

            upload_results = await asyncio.gather(
                upload_object(car_key, car_data, car_content_type),
                upload_object(licence_key, licence_data, licence_content_type),
                return_exceptions=True,
            )

            for key, result in zip(
                (car_key, licence_key),
                upload_results,
            ):
                if not isinstance(result, BaseException):
                    uploaded_keys.append(key)

            upload_errors = [
                result
                for result in upload_results
                if isinstance(result, BaseException)
            ]
            if upload_errors:
                raise RuntimeError(
                    "One or both images could not be uploaded to private storage."
                ) from upload_errors[0]

            await update_progress(
                "✅ Both images stored securely. Saving your listing…"
            )

            # Save listing + evidence atomically. Advisory lock scoped
            # by guild+seller re-checks cooldown/pending/duplicate
            # inside the transaction; uploads already happened outside
            # it, and a limit failure cleans them up (ValueError path).
            catalogue_id = None
            try:
                catalogue_entry, _conflict = \
                    await get_or_create_catalogue(
                        pool, guild_id=guild.id,
                        name=self.car_name,
                        state_price=self.state_price,
                        actor_discord_id=interaction.user.id)
                catalogue_id = catalogue_entry["id"]
            except Exception:
                logger.exception(
                    "[KAT] Catalogue link failed; listing continues.")
            listing_id = await create_vehicle_listing_atomic(
                pool,
                guild_id=guild.id,
                seller_discord_id=interaction.user.id,
                car_name=self.car_name,
                state_price=self.state_price,
                asking_price=self.selling_price,
                number_of_owners=self.owners,
                submission_channel_id=self.submission_channel_id,
                review_channel_id=review_channel.id,
                public_channel_id=listings_channel.id,
                catalogue_id=catalogue_id,
                images=[
                    {
                        "image_type": "CAR_SCREENSHOT",
                        "bucket_name": BUCKET_NAME,
                        "object_key": car_key,
                        "original_filename": car_files[0].filename,
                        "content_type": car_content_type,
                        "file_size_bytes": len(car_data),
                    },
                    {
                        "image_type": "LICENSE_SCREENSHOT",
                        "bucket_name": BUCKET_NAME,
                        "object_key": licence_key,
                        "original_filename": licence_files[0].filename,
                        "content_type": licence_content_type,
                        "file_size_bytes": len(licence_data),
                    },
                ],
            )

            database_saved = True
            await update_progress(
                "✅ Listing saved. Posting the public listing and private staff copy…"
            )

            car_filename = f"car.{car_extension}"
            licence_filename = f"licence.{licence_extension}"

            # Copy 1: private staff approval/evidence channel.
            # Both screenshots are attached here, with persistent
            # Approve / Reject / View Evidence buttons. The licence is
            # never attached to, linked from, or previewed in the
            # public channel.
            listing_record = {
                "id": listing_id,
                "guild_id": guild_id,
                "seller_discord_id": seller_id,
                "car_name": self.car_name,
                "state_price": self.state_price,
                "asking_price": self.selling_price,
                "number_of_owners": self.owners,
                "status": "PENDING",
            }
            review_embed = build_review_embed(
                listing_record,
                image_filename=car_filename,
            )

            # Build both channel messages, then send them concurrently.
            # The staff copy contains both images; the public copy
            # contains only the car screenshot, never the licence.
            # The public copy is visible as pending staff verification
            # until staff approve (VERIFIED) or reject (removed).
            public_embed = build_public_embed(
                listing_record,
                image_filename=car_filename,
            )

            review_send = send_to_channel(review_channel,
                content=f"Staff approval copy — vehicle listing **#{listing_id}**",
                embed=review_embed,
                files=[
                    discord.File(BytesIO(car_data), filename=car_filename),
                    discord.File(BytesIO(licence_data), filename=licence_filename),
                ],
                view=VehicleReviewView(listing_id),
                allowed_mentions=discord.AllowedMentions.none(),
            )

            public_send = send_to_channel(listings_channel,
                content=f"New vehicle listing — **#{listing_id}**",
                embed=public_embed,
                file=discord.File(BytesIO(car_data), filename=car_filename),
                allowed_mentions=discord.AllowedMentions.none(),
            )

            send_results = await asyncio.gather(
                review_send,
                public_send,
                return_exceptions=True,
            )

            review_result, public_result = send_results

            if not isinstance(review_result, BaseException):
                review_message = review_result
            else:
                logger.error(
                    "[KAT] Staff review message failed for listing %s: %s",
                    listing_id,
                    type(review_result).__name__,
                )

            if not isinstance(public_result, BaseException):
                public_message = public_result
            else:
                logger.error(
                    "[KAT] Public message failed for listing %s: %s",
                    listing_id,
                    type(public_result).__name__,
                )

            if review_message is None and public_message is None:
                raise RuntimeError(
                    "Both Discord listing messages failed to send."
                )

            # Persist each successful message reference reliably:
            # COALESCE keeps existing IDs, a failed write is retried
            # once, and missing/failed copies are queued for durable
            # recovery instead of being lost or duplicated blindly.
            ids_saved = False
            for _attempt in range(2):
                try:
                    await record_message_ids(
                        pool,
                        listing_id=listing_id,
                        guild_id=guild.id,
                        review_channel_id=review_channel.id,
                        review_message_id=(
                            review_message.id if review_message else None
                        ),
                        public_channel_id=listings_channel.id,
                        public_message_id=(
                            public_message.id if public_message else None
                        ),
                    )
                    ids_saved = True
                    break
                except Exception:
                    logger.exception(
                        "[KAT] Message ID persistence failed for %s.",
                        listing_id,
                    )
            try:
                if review_message is None or not ids_saved:
                    await enqueue_action(
                        pool, guild_id=guild.id, listing_id=listing_id,
                        action_type=ACTION_REVIEW_UPDATE,
                        dedupe_key=f"vehicle:{listing_id}:review:PENDING",
                    )
                if public_message is None or not ids_saved:
                    await enqueue_action(
                        pool, guild_id=guild.id, listing_id=listing_id,
                        action_type=ACTION_PUBLIC_UPDATE,
                        dedupe_key=f"vehicle:{listing_id}:public:PENDING",
                    )
            except Exception:
                logger.exception(
                    "[KAT] Could not queue message recovery for %s.",
                    listing_id,
                )

            try:
                async with pool.acquire() as connection:
                    await connection.execute(
                        """
                        INSERT INTO staff_audit_logs (
                            guild_id, actor_discord_id, action_key,
                            target_type, target_id, reason, details
                        )
                        VALUES (
                            $1, $2, 'VEHICLE_SUBMITTED',
                            'VEHICLE_LISTING', $3,
                            'Member submitted a vehicle listing',
                            jsonb_build_object(
                                'review_channel_id', $4,
                                'review_message_id', $5,
                                'public_channel_id', $6,
                                'public_message_id', $7
                            )
                        )
                        """,
                        guild_id,
                        seller_id,
                        str(listing_id),
                        str(review_channel.id),
                        str(review_message.id) if review_message else None,
                        str(listings_channel.id),
                        str(public_message.id) if public_message else None,
                    )
            except Exception:
                logger.exception(
                    "[KAT] Submission audit failed for %s.", listing_id
                )

            elapsed = time.perf_counter() - started_at
            if review_message is not None and public_message is not None:
                result_text = (
                    f"✅ Listing `#{listing_id}` submitted and pending "
                    "staff verification.\n"
                    f"Public copy: {listings_channel.mention}\n"
                    "Staff will approve or reject it from the private "
                    "review copy, and you will receive a DM with the "
                    "decision. Licence evidence is attached only to "
                    "the staff copy."
                )
            elif review_message is not None:
                result_text = (
                    f"⚠️ Listing `#{listing_id}` and its private "
                    "evidence were saved for staff review, but the "
                    "public post failed. Staff can still approve or "
                    "reject it, and approval will repost it publicly."
                )
            else:
                result_text = (
                    f"⚠️ Listing `#{listing_id}` was saved and posted "
                    "publicly as pending, but the private staff copy "
                    "failed. Ask an administrator to run "
                    f"`/market_review_repost {listing_id}`."
                )
            logger.info(
                "[KAT] Vehicle listing %s processed in %.2fs (public=%s, staff=%s)",
                listing_id,
                elapsed,
                public_message is not None,
                review_message is not None,
            )
            await progress_message.edit(
                content=f"{result_text}\n⏱️ Processing time: {elapsed:.1f}s"
            )

        except ValueError as error:
            logger.warning(
                "[KAT] Vehicle submission rejected: %s",
                str(error),
            )

            if not database_saved:
                await self.cleanup_uploaded_objects(uploaded_keys)

            await progress_message.edit(
                content=f"⚠️ {error}"
            )

        except Exception:
            logger.exception("[KAT] Vehicle submission failed")

            # Once saved, preserve evidence and the staff copy. Do not delete
            # permanent records just because a later Discord send/update failed.
            if not database_saved:
                await self.cleanup_uploaded_objects(uploaded_keys)

            if database_saved:
                if public_message is not None and review_message is not None:
                    message = (
                        f"⚠️ Listing `#{listing_id}` was stored and copied "
                        "to staff, but a later database update failed. "
                        "Please contact an administrator."
                    )
                elif review_message is not None:
                    message = (
                        f"⚠️ Listing `#{listing_id}` and its private evidence "
                        "were saved, but the public post failed. Staff can "
                        "recover it from the approval channel."
                    )
                else:
                    message = (
                        f"⚠️ Listing `#{listing_id}` and its evidence were "
                        "stored, but the Discord notification failed. "
                        "Ask an administrator to run "
                        f"`/market_review_repost {listing_id}`."
                    )
            else:
                message = (
                    "⚠️ Your submission could not be completed. "
                    "Please try again or contact staff."
                )

            await progress_message.edit(
                content=message
            )

    @staticmethod
    async def cleanup_uploaded_objects(object_keys: list[str]):
        """Remove storage uploads if the database transaction did not commit."""

        for object_key in object_keys:
            try:
                await delete_object(object_key)
            except Exception:
                logger.exception(
                    "[KAT] Failed to clean up storage object %s",
                    object_key,
                )


# ============================================================
# CARS MENU
# ============================================================

class CarsMenu(KATView):

    def __init__(self):
        super().__init__(timeout=180)

    @discord.ui.button(
        label="Search Cars",
        emoji="🔎",
        style=discord.ButtonStyle.primary,
    )
    async def search(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ):
        cog = interaction.client.get_cog("MarketplaceCategories")
        if cog is None:
            await interaction.response.send_message(
                "Marketplace search is unavailable.", ephemeral=True)
            return
        from kat_market.cogs.marketplace_categories import SearchModal
        await interaction.response.send_modal(SearchModal(cog, "CAR"))

    @discord.ui.button(
        label="Sell a Car",
        emoji="💰",
        style=discord.ButtonStyle.success,
    )
    async def sell(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ):
        await interaction.response.send_modal(VehicleModal())

    @discord.ui.button(
        label="My Listings",
        emoji="👤",
        style=discord.ButtonStyle.secondary,
    )
    async def mine(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ):
        cog = interaction.client.get_cog("MarketplaceCategories")
        if cog is None:
            await interaction.response.send_message(
                "My Listings is unavailable.", ephemeral=True)
            return
        await safe_defer(interaction, ephemeral=True, thinking=True)
        await cog.send_results(
            interaction, "CAR", query="", max_price=None, page=0,
            mine=True)


# ============================================================
# MAIN MARKET PANEL
# ============================================================

class MarketView(KATView):

    def __init__(self):
        super().__init__(timeout=None)

    async def category(
        self,
        interaction: discord.Interaction,
        name: str,
    ):
        if name == "Cars":
            embed = discord.Embed(
                title="Cars Marketplace",
                description="Choose what you want to do.",
                color=discord.Color.blue(),
            )

            await interaction.response.send_message(
                embed=embed,
                view=CarsMenu(),
                ephemeral=True,
            )
            return

        cog = interaction.client.get_cog("MarketplaceCategories")
        if cog is None:
            await interaction.response.send_message(
                "Marketplace categories are unavailable.",
                ephemeral=True,
            )
            return
        category = {
            "Skins": "SKIN",
            "Houses & Apartments": "PROPERTY",
            "Businesses": "BUSINESS",
            "Other Items": "OTHER",
        }[name]
        await cog.open_category(interaction, category)

    @discord.ui.button(
        label="Cars",
        emoji="🚗",
        style=discord.ButtonStyle.primary,
        custom_id="kat:market:cars",
    )
    async def cars(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ):
        await self.category(interaction, "Cars")

    @discord.ui.button(
        label="Skins",
        emoji="👕",
        style=discord.ButtonStyle.primary,
        custom_id="kat:market:skins",
    )
    async def skins(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ):
        await self.category(interaction, "Skins")

    @discord.ui.button(
        label="Houses & Apartments",
        emoji="🏠",
        style=discord.ButtonStyle.primary,
        custom_id="kat:market:properties",
    )
    async def properties(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ):
        await self.category(interaction, "Houses & Apartments")

    @discord.ui.button(
        label="Businesses",
        emoji="🏢",
        style=discord.ButtonStyle.primary,
        custom_id="kat:market:businesses",
    )
    async def businesses(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ):
        await self.category(interaction, "Businesses")

    @discord.ui.button(
        label="Other Items",
        emoji="📦",
        style=discord.ButtonStyle.secondary,
        custom_id="kat:market:other",
    )
    async def other(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ):
        await self.category(interaction, "Other Items")


# ============================================================
# MARKETPLACE COG
# ============================================================

class Marketplace(commands.Cog):

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.bot.add_view(MarketView())

    # --------------------------------------------------------
    # /market
    # --------------------------------------------------------

    market = app_commands.Group(
        name="market", description="KAT Market.")

    @market.command(
        name="open",
        description="Open KAT Market.",
    )
    @app_commands.guild_only()
    async def market_open(
        self,
        interaction: discord.Interaction,
    ):
        embed = discord.Embed(
            title="KAT MARKET",
            description="Welcome to KAT Market!\n\nChoose a category below.",
            color=discord.Color.from_rgb(35, 39, 42),
        )

        embed.add_field(
            name="🚗 Cars",
            value="Vehicle listings",
            inline=True,
        )
        embed.add_field(
            name="👕 Skins",
            value="Skin listings",
            inline=True,
        )
        embed.add_field(
            name="🏠 Houses & Apartments",
            value="Property listings",
            inline=True,
        )
        embed.add_field(
            name="🏢 Businesses",
            value="Business listings",
            inline=True,
        )
        embed.add_field(
            name="📦 Other Items",
            value="Other game items",
            inline=True,
        )

        embed.set_footer(
            text="KAT Market | Grand Mobile RP Server 2"
        )

        await interaction.response.send_message(
            embed=embed,
            view=MarketView(),
        )

    # --------------------------------------------------------
    # /market_setup
    # --------------------------------------------------------

    @app_commands.command(
        name="market_setup",
        description="Configure KAT Market review and listing channels.",
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(
        review_channel="Channel where staff evidence copies are sent.",
        listings_channel="Channel where new vehicle listings are posted.",
    )
    async def market_setup(
        self,
        interaction: discord.Interaction,
        review_channel: discord.TextChannel,
        listings_channel: discord.TextChannel,
    ):
        await safe_defer(interaction, 
            ephemeral=True,
            thinking=True,
        )

        try:
            guild = interaction.guild

            if guild is None:
                await interaction.followup.send(
                    "This command can only be used inside a server.",
                    ephemeral=True,
                )
                return

            if review_channel.id == listings_channel.id:
                await interaction.followup.send(
                    "Please choose two different channels.",
                    ephemeral=True,
                )
                return

            # Channel privacy and permissions are managed manually in Discord.

            # Cooldown, pending cap and duplicate prevention run
            # before any storage upload, so blocked submissions
            # never create orphan evidence objects.
            block_reason = await check_submission_limits(
                pool,
                guild_id=guild.id,
                seller_discord_id=interaction.user.id,
                car_name=self.car_name,
                asking_price=self.selling_price,
            )
            if block_reason:
                raise ValueError(block_reason)

            pool = get_pool()
            guild_id = str(guild.id)
            actor_id = str(interaction.user.id)

            async with pool.acquire() as connection:
                async with connection.transaction():

                    server = await connection.fetchrow(
                        """
                        SELECT
                            s.server_status,
                            COALESCE(a.access_status, 'UNKNOWN') AS access_status
                        FROM connected_servers AS s
                        LEFT JOIN server_access_control AS a
                            ON a.guild_id = s.guild_id
                        WHERE s.guild_id = $1
                        """,
                        guild_id,
                    )

                    if server is None:
                        await interaction.followup.send(
                            "This server is not registered with KAT Market yet.",
                            ephemeral=True,
                        )
                        return

                    if (
                        server["server_status"] != "ACTIVE"
                        or server["access_status"] != "ACTIVE"
                    ):
                        await interaction.followup.send(
                            "This server is not currently authorised to configure KAT Market.",
                            ephemeral=True,
                        )
                        return

                    channel_bindings = (
                        ("VEHICLE_REVIEW", review_channel),
                        ("VEHICLE_LISTINGS", listings_channel),
                    )

                    for channel_key, channel in channel_bindings:
                        await connection.execute(
                            """
                            INSERT INTO server_channel_bindings (
                                guild_id,
                                channel_key,
                                discord_channel_id,
                                channel_type,
                                is_required,
                                configured_by_discord_id
                            )
                            VALUES ($1, $2, $3, 'TEXT', TRUE, $4)
                            ON CONFLICT (guild_id, channel_key)
                            DO UPDATE SET
                                discord_channel_id = EXCLUDED.discord_channel_id,
                                channel_type = EXCLUDED.channel_type,
                                is_required = TRUE,
                                configured_by_discord_id = EXCLUDED.configured_by_discord_id,
                                updated_at = NOW()
                            """,
                            guild_id,
                            channel_key,
                            str(channel.id),
                            actor_id,
                        )

                    await connection.execute(
                        """
                        UPDATE connected_servers
                        SET
                            setup_status = CASE
                                WHEN setup_status = 'NOT_CONFIGURED'
                                THEN 'IN_PROGRESS'
                                ELSE setup_status
                            END,
                            updated_at = NOW()
                        WHERE guild_id = $1
                        """,
                        guild_id,
                    )

            embed = discord.Embed(
                title="KAT Market Channel Setup",
                description="Vehicle marketplace channels saved successfully.",
                color=discord.Color.green(),
            )

            embed.add_field(
                name="Private Staff Review",
                value=review_channel.mention,
                inline=False,
            )
            embed.add_field(
                name="Public Vehicle Listings",
                value=listings_channel.mention,
                inline=False,
            )
            embed.set_footer(
                text="New submissions appear publicly as pending; channel privacy is managed in Discord."
            )

            await interaction.followup.send(
                embed=embed,
                ephemeral=True,
            )

            logger.info(
                "[KAT] Marketplace channels configured for guild %s",
                guild_id,
            )

        except Exception:
            logger.exception("[KAT] Marketplace channel setup failed")

            await interaction.followup.send(
                "Could not save marketplace channel settings. "
                "Please check the bot permissions and try again.",
                ephemeral=True,
            )


    @market.command(
        name="setup",
        description="Auto-create KAT Market channels.")
    @app_commands.guild_only()
    async def market_setup_cmd(self, interaction):
        from kat_market.cogs.market_setup import (
            show_setup_panel)
        await show_setup_panel(interaction)

    @market.command(
        name="repair",
        description="Recreate missing KAT Market channels.")
    @app_commands.guild_only()
    async def market_repair_cmd(self, interaction):
        from kat_market.cogs.market_setup import (
            show_setup_panel)
        await show_setup_panel(interaction)


async def setup(bot: commands.Bot):
    await bot.add_cog(Marketplace(bot))

