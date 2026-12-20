"""Vehicle catalogue + wishlist commands (Milestone C)."""

import logging
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks

from kat_market.database.connection import get_pool
from kat_market.services.catalogue import (
    add_alias,
    add_wishlist,
    expire_wishlist_entries,
    get_or_create_catalogue,
    list_wishlist,
    match_wishlist_for_listing,
    remove_wishlist,
    renew_wishlist,
    search_catalogue,
    set_reference_image,
    staff_correct_catalogue,
)
from kat_market.services.staff_permissions import has_permission
from kat_market.utils.interactions import (
    safe_defer)

logger = logging.getLogger("kat_market.catalogue_cog")


def money(value) -> str:
    return f"${int(value):,}" if value is not None else "—"


class Catalogue(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        if not self._expiry_loop.is_running():
            self._expiry_loop.start()

    async def cog_unload(self):
        self._expiry_loop.cancel()

    @tasks.loop(hours=6)
    async def _expiry_loop(self):
        try:
            expired = await expire_wishlist_entries(get_pool())
        except Exception:
            logger.exception("[KAT] Wishlist expiry failed.")
            return
        for entry in expired:
            try:
                user = self.bot.get_user(
                    int(entry["user_discord_id"])) or \
                    await self.bot.fetch_user(
                        int(entry["user_discord_id"]))
                await user.send(
                    f"⏰ Your wishlist entry **{entry['query_text']}** "
                    f"(#{entry['id']}) expired after 15 days. "
                    "Use `/wishlist renew` to reactivate it.")
            except Exception:
                logger.warning(
                    "Wishlist expiry DM failed for %s", entry["id"])

    @_expiry_loop.before_loop
    async def _before_expiry(self):
        await self.bot.wait_until_ready()

    async def _is_staff(self, interaction, permission="MARKETPLACE_MANAGE") -> bool:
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

    catalogue_group = app_commands.Group(
        name="catalogue", description="Vehicle catalogue.")
    wishlist_group = app_commands.Group(
        name="wishlist", description="Your vehicle wishlist.")

    @catalogue_group.command(
        name="search", description="Search the vehicle catalogue.")
    @app_commands.guild_only()
    async def catalogue_search(
        self, interaction: discord.Interaction, query: str = ""
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            rows = await search_catalogue(
                get_pool(), guild_id=interaction.guild_id, query=query)
        except Exception:
            logger.exception("Catalogue search failed.")
            await interaction.followup.send(
                "⚠️ Catalogue unavailable. Run the migration first.",
                ephemeral=True)
            return
        lines = []
        for row in rows:
            aliases = ", ".join(row.get("aliases") or [])
            lines.append(
                f"**#{row['id']} {row['name']}** — state price "
                f"{money(row.get('state_price'))}"
                + (f" · aka {aliases}" if aliases else "")
                + (" · 🖼️ image" if row.get("reference_image_key")
                   else " · No Image Available"))
        embed = discord.Embed(
            title="🚗 Vehicle Catalogue",
            description="\n".join(lines) or "No catalogue entries found.",
            color=discord.Color.blue())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @catalogue_group.command(
        name="add",
        description="Staff: add catalogue vehicle with reference image.")
    @app_commands.guild_only()
    @app_commands.describe(
        name="Vehicle name", state_price="State price",
        image="Reference car image (required)",
        alias="Optional alias")
    async def catalogue_add(
        self, interaction: discord.Interaction, name: str,
        state_price: int, image: discord.Attachment,
        alias: Optional[str] = None,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        try:
            entry, conflict = await get_or_create_catalogue(
                get_pool(), guild_id=interaction.guild_id, name=name,
                state_price=state_price,
                actor_discord_id=interaction.user.id)
            if conflict:
                entry = await staff_correct_catalogue(
                    get_pool(), guild_id=interaction.guild_id,
                    catalogue_id=entry["id"],
                    actor_discord_id=interaction.user.id,
                    state_price=state_price)
            if alias:
                await add_alias(
                    get_pool(), guild_id=interaction.guild_id,
                    catalogue_id=entry["id"], alias=alias,
                    actor_discord_id=interaction.user.id)
            data = await image.read()
            entry = await set_reference_image(
                get_pool(), catalogue_id=entry["id"],
                guild_id=interaction.guild_id,
                filename=image.filename,
                content_type=image.content_type, data=data,
                actor_discord_id=interaction.user.id)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"✅ Catalogue **#{entry['id']} {entry['name']}** — "
            f"state price {money(entry.get('state_price'))} · "
            f"reference image saved permanently.",
            ephemeral=True)

    @catalogue_group.command(
        name="view", description="View a catalogue vehicle + image.")
    @app_commands.guild_only()
    async def catalogue_view(
        self, interaction: discord.Interaction, query: str):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        rows = await search_catalogue(
            get_pool(), guild_id=interaction.guild_id,
            query=query, limit=1)
        if not rows:
            await interaction.followup.send(
                "No catalogue entry found.", ephemeral=True)
            return
        row = rows[0]
        embed = discord.Embed(
            title=f"🚗 #{row['id']} {row['name']}",
            description=f"State price: {money(row.get('state_price'))}",
            color=discord.Color.violet())
        file = None
        if row.get("reference_image_key"):
            try:
                from kat_market.services.object_storage import (
                    download_object)
                import io as _io
                data = await download_object(
                    row["reference_image_key"])
                ext = row["reference_image_key"].rsplit(".", 1)[-1]
                file = discord.File(
                    _io.BytesIO(data), filename=f"vehicle.{ext}")
                embed.set_image(url=f"attachment://vehicle.{ext}")
            except Exception:
                embed.description += "\n🖼️ Image unavailable."
        else:
            embed.description += "\n🖼️ No Image Available"
        await interaction.followup.send(
            embed=embed, file=file, ephemeral=True)

    @catalogue_group.command(
        name="replace-image",
        description="Staff: replace catalogue reference image.")
    @app_commands.guild_only()
    async def catalogue_replace_image(
        self, interaction: discord.Interaction, catalogue_id: int,
        image: discord.Attachment):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        try:
            entry = await set_reference_image(
                get_pool(), catalogue_id=catalogue_id,
                guild_id=interaction.guild_id,
                filename=image.filename,
                content_type=image.content_type,
                data=await image.read(),
                actor_discord_id=interaction.user.id)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"✅ Reference image updated for "
            f"**#{entry['id']} {entry['name']}**.",
            ephemeral=True)

    @wishlist_group.command(
        name="add", description="Add a vehicle to your wishlist (15 days).")
    @app_commands.guild_only()
    async def wishlist_add(
        self, interaction: discord.Interaction, vehicle: str,
        max_price: Optional[int] = None,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            entry = await add_wishlist(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id, query=vehicle,
                max_price=max_price)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"⭐ **{entry['query_text']}** added to your wishlist "
            f"(#{entry['id']}). I'll DM you when a matching verified "
            "listing appears. Expires in 15 days.",
            ephemeral=True)

    @wishlist_group.command(
        name="list", description="Show your wishlist.")
    @app_commands.guild_only()
    async def wishlist_list(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        rows = await list_wishlist(
            get_pool(), guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
        lines = [
            f"**#{r['id']} {r['query_text']}**"
            + (f" · max {money(r['max_price'])}"
               if r.get("max_price") else "")
            + f" · expires {str(r['expires_at'])[:10]}"
            for r in rows
        ]
        embed = discord.Embed(
            title="⭐ My Wishlist",
            description="\n".join(lines) or "Your wishlist is empty.",
            color=discord.Color.gold())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @wishlist_group.command(
        name="remove", description="Remove a wishlist entry.")
    @app_commands.guild_only()
    async def wishlist_remove(
        self, interaction: discord.Interaction, entry_id: int
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        removed = await remove_wishlist(
            get_pool(), guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id, entry_id=entry_id)
        await interaction.followup.send(
            "✅ Removed." if removed else "⚠️ Entry not found.",
            ephemeral=True)

    @wishlist_group.command(
        name="renew", description="Renew a wishlist entry for 15 days.")
    @app_commands.guild_only()
    async def wishlist_renew(
        self, interaction: discord.Interaction, entry_id: int
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            entry = await renew_wishlist(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id, entry_id=entry_id)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"♻️ **{entry['query_text']}** renewed for 15 days.",
            ephemeral=True)

    async def notify_wishlist_matches(self, listing) -> int:
        """DM wishlist owners about a newly approved car listing."""
        try:
            matches = await match_wishlist_for_listing(
                get_pool(), guild_id=int(listing["guild_id"]),
                listing_id=int(listing["id"]),
                car_name=listing.get("car_name") or "",
                asking_price=int(listing.get("asking_price") or 0),
                catalogue_id=listing.get("catalogue_id"),
                seller_discord_id=int(
                    listing["seller_discord_id"])
                if listing.get("seller_discord_id") else None)
        except Exception:
            logger.exception("Wishlist matching failed.")
            return 0
        sent = 0
        for entry in matches:
            try:
                user = self.bot.get_user(
                    int(entry["user_discord_id"])) or \
                    await self.bot.fetch_user(
                        int(entry["user_discord_id"]))
                await user.send(
                    f"⭐ Wishlist match: **{listing.get('car_name')}** "
                    f"listing #{listing['id']} is now verified at "
                    f"{money(listing.get('asking_price'))} "
                    "(asking price). Check the marketplace channel!")
                sent += 1
            except Exception:
                logger.warning(
                    "Wishlist DM failed for entry %s", entry["id"])
        return sent


async def setup(bot):
    await bot.add_cog(Catalogue(bot))
