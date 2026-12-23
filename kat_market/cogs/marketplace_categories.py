"""Milestone B category UI: Skins, Houses/Apartments, Businesses,
Other Items, plus Cars search/My Listings/manage.

Market -> Category -> Search / Sell / My Listings. Staff review uses
persistent buttons; public posts show only the first (public) image,
private profit/evidence screenshots stay in the staff copy.
"""

import asyncio
import logging
import re
import uuid
from io import BytesIO
from typing import Any, Dict, List, Optional

import discord
from discord.ext import commands, tasks

from kat_market.database.connection import get_pool
from kat_market.services.marketplace_listings import (
    BUSINESS_TYPES,
    OTHER_TYPES,
    PAGE_SIZE,
    PROPERTY_TYPES,
    create_listing_atomic,
    decide_listing,
    edit_car_price,
    edit_listing,
    get_images,
    get_listing,
    mark_sold,
    record_message_ids,
    renew_listing,
    search_cars,
    search_listings,
)
from kat_market.services.object_storage import (
    BUCKET_NAME,
    delete_object,
    download_object,
    upload_object,
)
from kat_market.services.staff_permissions import has_permission
from kat_market.services.vehicle_reviews import get_channel_binding
from kat_market.utils.interactions import (
    KATModal, KATView, safe_defer)

logger = logging.getLogger("kat_market.marketplace_categories")

CATEGORY_LABELS = {
    "SKIN": "👕 Skins",
    "PROPERTY": "🏠 Houses & Apartments",
    "BUSINESS": "🏢 Businesses",
    "OTHER": "📦 Other Items",
    "CAR": "🚗 Cars",
}
STATUS_EMOJI = {
    "PENDING": "🟠 Pending Staff Verification",
    "APPROVED": "✅ VERIFIED LISTING",
    "REJECTED": "🔴 REJECTED",
    "SOLD": "💰 SOLD",
    "EXPIRED": "⚪ EXPIRED",
}


def money(value) -> str:
    try:
        return f"${int(value):,}"
    except (TypeError, ValueError):
        return str(value)


def listing_embed(listing: Dict[str, Any], *, staff: bool = False,
                  image_filename: Optional[str] = None):
    details = listing.get("details") or {}
    if isinstance(details, str):
        import json
        try:
            details = json.loads(details)
        except ValueError:
            details = {}
    embed = discord.Embed(
        title=f"{listing.get('title')} — #{listing['id']}",
        description=STATUS_EMOJI.get(
            listing.get("status"), listing.get("status")
        ),
        color=discord.Color.green()
        if listing.get("status") == "APPROVED"
        else discord.Color.orange(),
    )
    embed.add_field(name="Category", value=str(
        listing.get("subcategory") or listing.get("category")))
    embed.add_field(name="Asking Price",
                    value=money(listing.get("asking_price")))
    if details.get("location"):
        embed.add_field(name="Location", value=str(details["location"]))
    if details.get("daily_revenue") is not None:
        embed.add_field(name="Daily Revenue",
                        value=money(details["daily_revenue"]))
    if details.get("property_number"):
        embed.add_field(name="Property Number",
                        value=str(details["property_number"]))
    if staff:
        embed.add_field(
            name="Seller",
            value=f"<@{listing.get('seller_discord_id')}> "
                  f"(`{listing.get('seller_discord_id')}`)",
            inline=False,
        )
    embed.set_footer(text="Asking price is not a verified sold price.")
    if image_filename:
        embed.set_image(url=f"attachment://{image_filename}")
    return embed


class ReviewView(KATView):
    def __init__(self, listing_id: int, disabled: bool = False):
        super().__init__(timeout=None)
        self.listing_id = listing_id
        for label, style, action in (
            ("✅ Approve", discord.ButtonStyle.success, "approve"),
            ("❌ Reject", discord.ButtonStyle.danger, "reject"),
            ("🔒 Evidence", discord.ButtonStyle.secondary, "evidence"),
        ):
            button = discord.ui.Button(
                label=label, style=style, disabled=disabled,
                custom_id=f"kat:market:{action}:{listing_id}",
            )
            button.callback = self._make_callback(action)
            self.add_item(button)

    def _make_callback(self, action):
        async def callback(interaction: discord.Interaction):
            cog = interaction.client.get_cog("MarketplaceCategories")
            if cog is None:
                await interaction.response.send_message(
                    "Marketplace is unavailable.", ephemeral=True)
                return
            await cog.review_action(interaction, self.listing_id, action)
        return callback


class _DynamicReviewButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"kat:market:(?P<action>approve|reject|evidence):(?P<id>[0-9]+)",
):
    def __init__(self, action: str, listing_id: int):
        super().__init__(discord.ui.Button(
            label=action.title(),
            custom_id=f"kat:market:{action}:{listing_id}",
        ))
        self.action = action
        self.listing_id = listing_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], int(match["id"]))

    async def callback(self, interaction: discord.Interaction):
        cog = interaction.client.get_cog("MarketplaceCategories")
        if cog is not None:
            await cog.review_action(
                interaction, self.listing_id, self.action)


class RejectModal(KATModal, title="Reject Listing"):
    reason = discord.ui.TextInput(
        label="Rejection reason", max_length=500,
        style=discord.TextStyle.paragraph)

    def __init__(self, cog, listing_id):
        super().__init__(timeout=300)
        self.cog = cog
        self.listing_id = listing_id

    async def on_submit(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        message = await self.cog.apply_decision(
            interaction, self.listing_id, "REJECTED",
            self.reason.value)
        await interaction.followup.send(message, ephemeral=True)


class SearchModal(KATModal, title="Search Listings"):
    query = discord.ui.TextInput(
        label="Search text (optional)", required=False, max_length=80)
    max_price = discord.ui.TextInput(
        label="Max asking price (optional)", required=False,
        max_length=15)

    def __init__(self, cog, category):
        super().__init__(timeout=300)
        self.cog = cog
        self.category = category

    async def on_submit(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            cap = (int(self.max_price.value.replace(",", ""))
                   if self.max_price.value.strip() else None)
        except ValueError:
            await interaction.followup.send(
                "Max price must be a number.", ephemeral=True)
            return
        await self.cog.send_results(
            interaction, self.category, query=self.query.value,
            max_price=cap, page=0, mine=False)


class ResultsView(KATView):
    def __init__(self, cog, category, query, max_price, page, mine,
                 total):
        super().__init__(timeout=300)
        self.cog, self.category = cog, category
        self.query, self.max_price = query, max_price
        self.page, self.mine, self.total = page, mine, total
        prev = discord.ui.Button(label="◀ Prev", disabled=page <= 0)
        prev.callback = self._go(-1)
        nxt = discord.ui.Button(
            label="Next ▶",
            disabled=(page + 1) * PAGE_SIZE >= total)
        nxt.callback = self._go(1)
        self.add_item(prev)
        self.add_item(nxt)

    def _go(self, delta):
        async def callback(interaction):
            await safe_defer(interaction, ephemeral=True)
            await self.cog.send_results(
                interaction, self.category, query=self.query,
                max_price=self.max_price, page=self.page + delta,
                mine=self.mine)
        return callback


class ManageModal(KATModal, title="Manage Listing"):
    listing_id = discord.ui.TextInput(label="Listing ID", max_length=12)
    value = discord.ui.TextInput(
        label="New asking / sold price (as applicable)",
        required=False, max_length=15)

    def __init__(self, cog, category, action):
        super().__init__(timeout=300)
        self.cog, self.category, self.action = cog, category, action

    async def on_submit(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            listing_id = int(self.listing_id.value)
            price = (int(self.value.value.replace(",", ""))
                     if self.value.value.strip() else None)
            message = await self.cog.manage_listing(
                interaction, self.category, self.action,
                listing_id, price)
        except (ValueError, Exception) as error:  # noqa: BLE001
            message = f"⚠️ {error}"
        await interaction.followup.send(message, ephemeral=True)


class CategoryMenu(KATView):
    def __init__(self, cog, category):
        super().__init__(timeout=300)
        self.cog, self.category = cog, category
        for label, action in (
            ("🔎 Search", "search"), ("💰 Sell", "sell"),
            ("👤 My Listings", "mine"),
        ):
            button = discord.ui.Button(
                label=label, style=discord.ButtonStyle.primary)
            button.callback = self._make(action)
            self.add_item(button)

    def _make(self, action):
        async def callback(interaction):
            if action == "search":
                await interaction.response.send_modal(
                    SearchModal(self.cog, self.category))
            elif action == "sell":
                await self.cog.start_sell(interaction, self.category)
            else:
                await safe_defer(interaction, 
                    ephemeral=True, thinking=True)
                await self.cog.send_results(
                    interaction, self.category, query="",
                    max_price=None, page=0, mine=True)
        return callback


class TypeSelectView(KATView):
    def __init__(self, cog, category, options):
        super().__init__(timeout=300)
        select = discord.ui.Select(
            placeholder="Choose type",
            options=[discord.SelectOption(label=o) for o in options])
        async def callback(interaction):
            await interaction.response.send_modal(
                DetailsModal(cog, category, select.values[0]))
        select.callback = callback
        self.add_item(select)


class DetailsModal(KATModal):
    def __init__(self, cog, category, subcategory):
        super().__init__(
            title=f"Sell — {CATEGORY_LABELS[category]}", timeout=300)
        self.cog, self.category = cog, category
        self.subcategory = subcategory
        self.title_input = discord.ui.TextInput(
            label=("Skin name or ID" if category == "SKIN" else
                   "Property name/title" if category == "PROPERTY" else
                   "Business name" if category == "BUSINESS" else
                   "Item name"),
            max_length=120)
        self.price_input = discord.ui.TextInput(
            label="Asking price", max_length=15)
        self.add_item(self.title_input)
        self.add_item(self.price_input)
        self.extra1 = self.extra2 = None
        if category == "PROPERTY":
            self.extra1 = discord.ui.TextInput(
                label="Property number", max_length=40)
            self.add_item(self.extra1)
        if category == "BUSINESS":
            self.extra1 = discord.ui.TextInput(
                label="Business location", max_length=120)
            self.extra2 = discord.ui.TextInput(
                label="Daily revenue", max_length=15)
            self.add_item(self.extra1)
            self.add_item(self.extra2)

    async def on_submit(self, interaction):
        try:
            price = int(self.price_input.value.replace(",", ""))
            if price <= 0:
                raise ValueError
            details: Dict[str, Any] = {}
            if self.category == "PROPERTY":
                details["property_number"] = self.extra1.value.strip()
                if not details["property_number"]:
                    raise ValueError("Property number required")
            if self.category == "BUSINESS":
                details["location"] = self.extra1.value.strip()
                details["daily_revenue"] = int(
                    self.extra2.value.replace(",", ""))
                if not details["location"] or details["daily_revenue"] < 0:
                    raise ValueError("Location/revenue invalid")
        except ValueError as error:
            await interaction.response.send_message(
                f"⚠️ Invalid details: {error}", ephemeral=True)
            return
        view = UploadPromptView(
            self.cog, self.category, self.subcategory,
            self.title_input.value.strip(), price, details,
            interaction.user.id, interaction.guild_id)
        await interaction.response.send_message(
            "Details saved. Press below to upload screenshots. "
            "The first image is public; extra/profit screenshots "
            "stay private for staff.",
            view=view, ephemeral=True)


class UploadPromptView(KATView):
    def __init__(self, cog, category, subcategory, title, price,
                 details, seller_id, guild_id):
        super().__init__(timeout=300)
        self.args = (cog, category, subcategory, title, price,
                     details, seller_id, guild_id)
        button = discord.ui.Button(
            label="📷 Upload Screenshots",
            style=discord.ButtonStyle.success)
        async def callback(interaction):
            if interaction.user.id != seller_id:
                await interaction.response.send_message(
                    "This form belongs to another member.",
                    ephemeral=True)
                return
            await interaction.response.send_modal(
                UploadModal(*self.args))
        button.callback = callback
        self.add_item(button)


class UploadModal(KATModal, title="Upload Screenshots"):
    def __init__(self, cog, category, subcategory, title, price,
                 details, seller_id, guild_id):
        super().__init__(timeout=300)
        self.cog, self.category = cog, category
        self.subcategory, self.title_text = subcategory, title
        self.price, self.details = price, details
        self.seller_id, self.guild_id = seller_id, guild_id
        self.main_upload = discord.ui.FileUpload(
            required=True, min_values=1,
            max_values=1 if category == "BUSINESS" else 5)
        self.add_item(discord.ui.Label(
            text="Listing screenshot(s)",
            description="First image appears publicly.",
            component=self.main_upload))
        self.profit_upload = None
        if category == "BUSINESS":
            self.profit_upload = discord.ui.FileUpload(
                required=True, min_values=10, max_values=10)
            self.add_item(discord.ui.Label(
                text="10 days profit screenshots (private)",
                description="Staff only, never public.",
                component=self.profit_upload))

    async def on_submit(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        message = await self.cog.submit_listing(
            interaction, self)
        await interaction.followup.send(message, ephemeral=True)


class MarketplaceCategories(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        if not self._expiry_worker.is_running():
            self._expiry_worker.start()

    async def cog_unload(self):
        self._expiry_worker.cancel()

    @tasks.loop(hours=1)
    async def _expiry_worker(self):
        """Expire due listings; update public posts; notify sellers."""
        try:
            from kat_market.services.marketplace_listings import (
                expire_due_listings,
            )
            expired = await expire_due_listings(get_pool())
            if expired:
                logger.info(
                    "[KAT] Expired %s listing(s).", expired)
        except Exception:
            logger.exception("Listing expiry worker failed.")

    @_expiry_worker.before_loop
    async def _before_expiry_worker(self):
        await self.bot.wait_until_ready()

    async def cog_load(self):
        self.bot.add_dynamic_items(_DynamicReviewButton)

    # ---- panel entry points ----
    async def open_category(self, interaction, category):
        embed = discord.Embed(
            title=f"{CATEGORY_LABELS[category]} Marketplace",
            description="Search, sell, or manage your listings.",
            color=discord.Color.blue())
        await interaction.response.send_message(
            embed=embed, view=CategoryMenu(self, category),
            ephemeral=True)

    async def start_sell(self, interaction, category):
        options = {
            "PROPERTY": PROPERTY_TYPES,
            "BUSINESS": BUSINESS_TYPES,
            "OTHER": OTHER_TYPES,
        }.get(category)
        if options:
            await interaction.response.send_message(
                "Choose the type first:",
                view=TypeSelectView(self, category, options),
                ephemeral=True)
        else:
            await interaction.response.send_modal(
                DetailsModal(self, category, None))

    # ---- search / my listings ----
    async def send_results(self, interaction, category, *, query,
                           max_price, page, mine):
        try:
            if category == "CAR":
                rows, total = await search_cars(
                    get_pool(), guild_id=interaction.guild_id,
                    query=query, max_price=max_price, page=page,
                    seller_discord_id=(
                        interaction.user.id if mine else None),
                    statuses=(
                        ("PENDING", "APPROVED", "REJECTED", "SOLD",
                         "EXPIRED") if mine else ("APPROVED",)))
                lines = [
                    f"**#{r['id']} {r['car_name']}** — "
                    f"{money(r['asking_price'])} · {r['status']}"
                    for r in rows]
            else:
                rows, total = await search_listings(
                    get_pool(), guild_id=interaction.guild_id,
                    category=category, query=query,
                    max_price=max_price, page=page,
                    seller_discord_id=(
                        interaction.user.id if mine else None),
                    statuses=(
                        ("PENDING", "APPROVED", "REJECTED", "SOLD",
                         "EXPIRED") if mine else ("APPROVED",)))
                lines = [
                    f"**#{r['id']} {r['title']}** — "
                    f"{money(r['asking_price'])} · {r['status']}"
                    for r in rows]
        except Exception:
            logger.exception("[KAT] Marketplace search failed.")
            await interaction.followup.send(
                "⚠️ Search failed. Make sure the migration has run.",
                ephemeral=True)
            return
        embed = discord.Embed(
            title=("My Listings" if mine else "Search Results")
                  + f" — {CATEGORY_LABELS[category]}",
            description="\n".join(lines) or "No listings found.",
            color=discord.Color.blue())
        embed.set_footer(
            text=f"Page {page + 1} · {total} listing(s) · "
                 "asking prices, not verified sold prices")
        view = ResultsView(self, category, query, max_price, page,
                           mine, total)
        if mine:
            for label, action in (
                ("✏️ Edit Price", "edit"),
                ("💰 Mark Sold", "sold"),
                ("♻️ Renew", "renew"),
            ):
                button = discord.ui.Button(label=label)
                async def callback(interaction, action=action):
                    await interaction.response.send_modal(
                        ManageModal(self, category, action))
                button.callback = callback
                view.add_item(button)
        await interaction.followup.send(
            embed=embed, view=view, ephemeral=True)

    async def manage_listing(self, interaction, category, action,
                             listing_id, price):
        guild_id, seller_id = interaction.guild_id, interaction.user.id
        if action == "edit":
            if not price:
                return "Enter the new asking price."
            if category == "CAR":
                listing = await edit_car_price(
                    get_pool(), listing_id=listing_id,
                    guild_id=guild_id, seller_discord_id=seller_id,
                    new_price=price)
            else:
                listing = await edit_listing(
                    get_pool(), listing_id=listing_id,
                    guild_id=guild_id, seller_discord_id=seller_id,
                    new_price=price)
            note = (" Sent back for staff re-review."
                    if listing["status"] == "PENDING" else "")
            return f"✅ Listing #{listing_id} updated.{note}"
        if action == "sold":
            listing = await mark_sold(
                get_pool(), listing_id=listing_id, guild_id=guild_id,
                seller_discord_id=seller_id, sold_price=price,
                table=("vehicle_listings" if category == "CAR"
                       else "marketplace_listings"),
                category=category)
            return (f"💰 Listing #{listing_id} marked sold. "
                    "Sale record is unverified until transaction "
                    "confirmation.")
        if action == "renew":
            await renew_listing(
                get_pool(), listing_id=listing_id, guild_id=guild_id,
                seller_discord_id=seller_id,
                table=("vehicle_listings" if category == "CAR"
                       else "marketplace_listings"))
            return f"♻️ Listing #{listing_id} renewed."
        return "Unknown action."

    # ---- submission ----
    async def _channels(self, guild, category=None):
        pool = get_pool()
        review_id = await get_channel_binding(
            pool, guild_id=guild.id, channel_key="MARKET_REVIEW")
        cat_key = {"CAR": "CARS", "SKIN": "SKINS",
                   "PROPERTY": "HOUSES",
                   "BUSINESS": "BUSINESSES",
                   "OTHER": "OTHER"}.get(category or "")
        public_id = None
        if cat_key:
            public_id = await get_channel_binding(
                pool, guild_id=guild.id, channel_key=cat_key)
        if not public_id:
            public_id = await get_channel_binding(
                pool, guild_id=guild.id,
                channel_key="MARKET_LISTINGS")
        if not review_id:
            review_id = await get_channel_binding(
                pool, guild_id=guild.id, channel_key="VEHICLE_REVIEW")
        if not public_id:
            public_id = await get_channel_binding(
                pool, guild_id=guild.id,
                channel_key="VEHICLE_LISTINGS")
        def resolve(channel_id):
            if not channel_id:
                return None
            channel = guild.get_channel(int(channel_id))
            return channel if isinstance(
                channel, (discord.TextChannel,
                          discord.ForumChannel)) else None
        review = resolve(review_id)
        public = resolve(public_id)
        if public is None:
            for wanted in ("cars", "marketplace",
                           "vehicle-market"):
                for candidate in guild.channels:
                    if candidate.name == wanted or \
                            candidate.name.endswith(
                                "・" + wanted):
                        public = candidate
                        break
                if public is not None:
                    break
        if review is None:
            review = public
        return review, public

    async def submit_listing(self, interaction, modal: UploadModal):
        from kat_market.cogs.marketplace import read_uploaded_image
        if interaction.guild is None or \
                interaction.guild_id != modal.guild_id or \
                interaction.user.id != modal.seller_id:
            return "⚠️ Submission server/member could not be verified."
        review_channel, public_channel = await self._channels(
            interaction.guild, modal.category)
        if review_channel is None or public_channel is None:
            return ("⚠️ Marketplace channels are not configured. "
                    "An administrator must run /market setup first.")
        uploads = []
        for f in modal.main_upload.values or []:
            uploads.append((f, "LISTING_SCREENSHOT", True))
        if modal.profit_upload is not None:
            profit_files = modal.profit_upload.values or []
            if len(profit_files) != 10:
                await interaction.followup.send(
                    "⚠️ Businesses require exactly 10 profit "
                    "screenshots (10 days of evidence).",
                    ephemeral=True)
                return
            for f in profit_files:
                uploads.append((f, "PROFIT_SCREENSHOT", False))
        if not uploads:
            return "⚠️ At least one screenshot is required."
        uploaded_keys: List[str] = []
        images = []
        file_data = []
        try:
            submission_key = uuid.uuid4().hex
            for index, (attachment, image_type, is_public) in \
                    enumerate(uploads):
                data, content_type, extension = \
                    await read_uploaded_image(attachment)
                key = (f"market/{modal.category.lower()}/"
                       f"{modal.guild_id}/{submission_key}/"
                       f"{index}.{extension}")
                try:
                    await upload_object(key, data, content_type)
                except Exception:
                    pass  # storage optional; Discord file publishes
                uploaded_keys.append(key)
                images.append({
                    "image_type": image_type,
                    "bucket_name": BUCKET_NAME,
                    "object_key": key,
                    "original_filename": attachment.filename,
                    "content_type": content_type,
                    "file_size_bytes": len(data),
                    "is_public": is_public and index == 0,
                })
                file_data.append((data, f"image{index}.{extension}",
                                  is_public))
            listing_id = await create_listing_atomic(
                get_pool(), guild_id=modal.guild_id,
                seller_discord_id=modal.seller_id,
                category=modal.category,
                subcategory=modal.subcategory, title=modal.title_text,
                asking_price=modal.price, details=modal.details,
                images=images, review_channel_id=review_channel.id,
                public_channel_id=public_channel.id)
        except ValueError as error:
            for key in uploaded_keys:
                try:
                    await delete_object(key)
                except Exception:
                    logger.exception("Cleanup failed for %s", key)
            return f"⚠️ {error}"
        except Exception:
            logger.exception("[KAT] Marketplace submission failed.")
            for key in uploaded_keys:
                try:
                    await delete_object(key)
                except Exception:
                    pass
            return "⚠️ Submission failed. Please try again."

        listing = await get_listing(
            get_pool(), listing_id=listing_id, guild_id=modal.guild_id)
        public_file = discord.File(
            BytesIO(file_data[0][0]), filename=file_data[0][1])
        review_files = [
            discord.File(BytesIO(data), filename=name)
            for data, name, _ in file_data[:10]
        ]
        review_message = public_message = None
        try:
            from kat_market.cogs.marketplace import send_to_channel
            review_message = await send_to_channel(review_channel,
                content=f"Staff review — listing **#{listing_id}**",
                embed=listing_embed(
                    listing, staff=True,
                    image_filename=file_data[0][1]),
                files=review_files, view=ReviewView(listing_id),
                allowed_mentions=discord.AllowedMentions.none())
            if len(file_data) > 10:
                await send_to_channel(review_channel,
                    f"Private evidence (continued) for #{listing_id}:",
                    files=[
                        discord.File(BytesIO(data), filename=name)
                        for data, name, _ in file_data[10:]
                    ])
        except discord.HTTPException:
            logger.exception("Review post failed for %s", listing_id)
        try:
            public_message = await send_to_channel(public_channel,
                content=f"New listing — **#{listing_id}**",
                embed=listing_embed(
                    listing, image_filename=file_data[0][1]),
                file=public_file,
                allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            logger.exception("Public post failed for %s", listing_id)
        try:
            await record_message_ids(
                get_pool(), listing_id=listing_id,
                guild_id=modal.guild_id,
                review_channel_id=review_channel.id,
                review_message_id=(
                    review_message.id if review_message else None),
                public_channel_id=public_channel.id,
                public_message_id=(
                    public_message.id if public_message else None))
        except Exception:
            logger.exception("Message ID save failed for %s", listing_id)
        try:
            from kat_market.services.global_marketplace import (
                distribute)
            await distribute(
                interaction.client, get_pool(),
                listing_id=listing_id, category=modal.category,
                source_guild_id=modal.guild_id,
                embed_factory=lambda: listing_embed(
                    listing, staff=False,
                    image_filename=file_data[0][1]),
                file_bytes=file_data[0][0],
                filename=file_data[0][1])
        except Exception:
            logger.exception("Global distribution failed")
        return (f"✅ Listing `#{listing_id}` published "
                "globally across KAT partner servers.")

    # ---- staff review ----
    async def _can_review(self, interaction) -> bool:
        if interaction.guild_id is None:
            return False
        user = interaction.user
        role_ids = [r.id for r in (getattr(user, "roles", None) or [])]
        permissions = getattr(user, "guild_permissions", None)
        is_admin = bool(
            permissions and permissions.administrator) or (
            interaction.guild is not None
            and user.id == interaction.guild.owner_id)
        try:
            return await has_permission(
                get_pool(), guild_id=interaction.guild_id,
                user_id=user.id, role_ids=role_ids,
                permission_key="MARKETPLACE_REVIEW",
                is_administrator=is_admin)
        except Exception:
            return False

    async def review_action(self, interaction, listing_id, action):
        if action == "reject":
            if not await self._can_review(interaction):
                await interaction.response.send_message(
                    "⛔ Staff only.", ephemeral=True)
                return
            await interaction.response.send_modal(
                RejectModal(self, listing_id))
            return
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._can_review(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        if action == "evidence":
            await self.send_evidence(interaction, listing_id)
            return
        message = await self.apply_decision(
            interaction, listing_id, "APPROVED", None)
        await interaction.followup.send(message, ephemeral=True)

    async def send_evidence(self, interaction, listing_id):
        listing = await get_listing(
            get_pool(), listing_id=listing_id,
            guild_id=interaction.guild_id)
        if listing is None:
            await interaction.followup.send(
                "⚠️ Listing not found in this server.", ephemeral=True)
            return
        images = await get_images(
            get_pool(), listing_id=listing_id,
            guild_id=interaction.guild_id)
        files = []
        for index, row in enumerate(images[:10]):
            try:
                data = await download_object(row["object_key"])
            except Exception:
                continue
            ext = (row.get("object_key") or "x.png").rsplit(".", 1)[-1]
            files.append(discord.File(
                BytesIO(data), filename=f"evidence{index}.{ext}"))
        if not files:
            await interaction.followup.send(
                "⚠️ Evidence could not be retrieved.", ephemeral=True)
            return
        await interaction.followup.send(
            f"🔒 Private evidence for listing #{listing_id}.",
            files=files, ephemeral=True)

    async def apply_decision(self, interaction, listing_id, decision,
                             reason):
        if not await self._can_review(interaction):
            return "⛔ Staff only."
        try:
            listing = await decide_listing(
                get_pool(), listing_id=listing_id,
                guild_id=interaction.guild_id,
                reviewer_discord_id=interaction.user.id,
                decision=decision, reason=reason)
        except ValueError as error:
            return f"⚠️ {error}"
        except Exception:
            logger.exception("Marketplace decision failed.")
            return "⚠️ Decision could not be saved."
        if listing is None:
            return (f"ℹ️ Listing #{listing_id} was already decided "
                    "or not found in this server.")
        # Reconcile public + review messages (best effort; decision
        # is already committed and never rolled back).
        guild = interaction.guild
        async def fetch(channel_id, message_id):
            if not channel_id or not message_id or guild is None:
                return None
            channel = guild.get_channel(int(channel_id))
            if not isinstance(channel, discord.TextChannel):
                return None
            try:
                return await channel.fetch_message(int(message_id))
            except discord.HTTPException:
                return None
        public_message = await fetch(
            listing.get("public_channel_id"),
            listing.get("public_message_id"))
        if public_message is not None:
            try:
                if decision == "REJECTED":
                    await public_message.delete()
                else:
                    filename = (
                        public_message.attachments[0].filename
                        if public_message.attachments else None)
                    await public_message.edit(
                        embed=listing_embed(
                            listing, image_filename=filename),
                        allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                logger.exception("Public reconcile failed.")
        review_message = interaction.message or await fetch(
            listing.get("review_channel_id"),
            listing.get("review_message_id"))
        if review_message is not None:
            try:
                filename = (
                    review_message.attachments[0].filename
                    if getattr(review_message, "attachments", None)
                    else None)
                await review_message.edit(
                    embed=listing_embed(
                        listing, staff=True, image_filename=filename),
                    view=ReviewView(listing_id, disabled=True),
                    allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                logger.exception("Review reconcile failed.")
        # Seller DM (at-least-once; failure does not undo decision).
        try:
            seller = self.bot.get_user(
                int(listing["seller_discord_id"])) or \
                await self.bot.fetch_user(
                    int(listing["seller_discord_id"]))
            text = (
                f"✅ Your listing **#{listing_id}** "
                f"({listing['title']}) was approved and verified."
                if decision == "APPROVED" else
                f"❌ Your listing **#{listing_id}** "
                f"({listing['title']}) was rejected.\n"
                f"**Reason:** {reason}")
            await seller.send(text)
        except Exception:
            logger.warning("Seller DM failed for %s", listing_id)
        return f"{'✅' if decision == 'APPROVED' else '❌'} Listing #{listing_id} {decision.lower()}."


async def setup(bot):
    await bot.add_cog(MarketplaceCategories(bot))
