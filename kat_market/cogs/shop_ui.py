"""Premium profile, shop, inventory UI (V17)."""

import secrets

import discord
from discord import app_commands
from discord.ext import commands

from kat_market import ui
from kat_market.database.connection import get_pool
from kat_market.services import profile as profile_service
from kat_market.services import shop as shop_service
from kat_market.services.economy import get_wallet
from kat_market.services.staff_permissions import has_permission
from kat_market.utils.interactions import (
    KATView, safe_defer, safe_edit_original, safe_error)


async def _deny(interaction, message):
    await safe_error(
        interaction, embed=ui.error("Something went wrong", message))


def profile_embed(user, data, section="Overview"):
    member, wallet, custom, stats = (
        data["member"], data["wallet"], data["custom"],
        data["stats"])
    theme = ui.THEMES.get(custom.get("theme") or "violet", ui.VIOLET)
    level, bar, to_next = ui.xp_bar(int(wallet.get("xp") or 0))
    title = custom.get("title") or wallet.get("profile_title") \
        or "KAT Member"
    embed = ui.embed(
        f"🐱 {user.display_name} — {title}",
        custom.get("about_me") or "Premium KAT Market member.",
        theme,
        thumbnail=user.display_avatar.url if user.display_avatar
        else None)
    if section == "Overview":
        embed.add_field(name="🆔 Member Code",
                        value=member.get("kat_member_code") or "—")
        embed.add_field(name="⭐ Level",
                        value=f"{level}\n{bar}\n{to_next} XP to next")
        embed.add_field(name="🏆 Reputation",
                        value=str(wallet.get("reputation") or 0))
        embed.add_field(name="🪙 Balance",
                        value=ui.coins(wallet.get("balance") or 0))
        embed.add_field(name="📦 Active Listings",
                        value=str(stats["active_listings"]))
        embed.add_field(name="✅ Verified Sales",
                        value=str(stats["verified_sales"]))
        embed.add_field(name="🎖️ Badges",
                        value=", ".join(data["badges"]) or "None yet")
        embed.add_field(name="📅 Registered",
                        value=str(member.get("created_at") or "—")[:10])
        embed.add_field(name="🟢 Status",
                        value=member.get("account_status") or "ACTIVE")
    elif section == "Statistics":
        for label, key in (
                ("Active listings", "active_listings"),
                ("Verified sales", "verified_sales"),
                ("Verified purchases", "verified_purchases"),
                ("Events attended", "events_attended"),
                ("Events hosted", "events_hosted"),
                ("Wishlist", "wishlist"),
                ("Badges", "badges"),
                ("Inventory items", "inventory_items")):
            embed.add_field(name=label, value=str(stats[key]))
    elif section == "Badges":
        embed.description = "\n".join(
            f"🎖️ {b}" for b in data["badges"]) or \
            "No badges yet — earn them through activity."
    elif section == "Customisation":
        embed.description = (
            f"Theme: **{custom.get('theme') or 'violet'}**\n"
            f"Banner: **{custom.get('banner_key') or 'none'}**\n"
            f"Frame: **{custom.get('frame_key') or 'none'}**\n"
            f"Title: **{title}**\n"
            "Buy cosmetics in `/shop`, equip from `/inventory`.")
    return embed


class ProfileView(KATView):
    def __init__(self, user):
        super().__init__(timeout=600)
        self.user = user

    async def _show(self, interaction, section):
        await safe_defer(interaction, ephemeral=False, thinking=False)
        data = await profile_service.profile_data(
            get_pool(), guild_id=interaction.guild_id,
            user_discord_id=self.user.id)
        await safe_edit_original(interaction, 
            embed=profile_embed(self.user, data, section),
            view=self)

    @discord.ui.button(label="Overview", emoji="🐱",
                       style=discord.ButtonStyle.primary)
    async def overview(self, interaction, button):
        await self._show(interaction, "Overview")

    @discord.ui.button(label="Statistics", emoji="📊")
    async def stats(self, interaction, button):
        await self._show(interaction, "Statistics")

    @discord.ui.button(label="Badges", emoji="🎖️")
    async def badges(self, interaction, button):
        await self._show(interaction, "Badges")

    @discord.ui.button(label="Customise", emoji="🎨")
    async def customise(self, interaction, button):
        await self._show(interaction, "Customisation")

    @discord.ui.button(label="Shop", emoji="🛒",
                       style=discord.ButtonStyle.success)
    async def shop_btn(self, interaction, button):
        await interaction.response.send_message(
            "Open `/shop` to browse cosmetics and utilities.",
            ephemeral=True)


class BuyConfirmView(KATView):
    def __init__(self, product, guild_id, user_id):
        super().__init__(timeout=180)
        self.product = product
        self.guild_id = guild_id
        self.user_id = user_id
        self.key = f"shop:{secrets.token_hex(12)}"

    @discord.ui.button(label="Confirm Purchase", emoji="✅",
                       style=discord.ButtonStyle.success)
    async def confirm(self, interaction, button):
        await safe_defer(interaction, ephemeral=False, thinking=False)
        if interaction.user.id != self.user_id:
            return await _deny(interaction, "Not your purchase.")
        try:
            result = await shop_service.buy(
                get_pool(), guild_id=self.guild_id,
                user_discord_id=self.user_id,
                identifier=self.product.get("product_key")
                or self.product["id"],
                idempotency_key=self.key)
        except ValueError as exc:
            return await _deny(interaction, str(exc))
        embed = ui.success(
            "PURCHASE SUCCESSFUL",
            f"**Product:** {result['item']['name']}\n"
            f"**Price:** {ui.coins(result['item']['price_coins'])}\n"
            f"**Transaction ID:** {result['transaction_id']}\n"
            f"**Remaining Balance:** "
            f"{ui.coins(result['balance_after'])}\n"
            "Equip it from `/inventory`.")
        await safe_edit_original(interaction, 
            embed=embed, view=None)

    @discord.ui.button(label="Cancel", emoji="✖️",
                       style=discord.ButtonStyle.danger)
    async def cancel(self, interaction, button):
        await interaction.response.edit_message(
            embed=ui.info("Purchase cancelled"), view=None)


class ShopUI(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(
        name="shop", description="🐱 KAT Coins Shop")
    @app_commands.guild_only()
    @app_commands.describe(category="Filter by category")
    async def shop(self, interaction,
                   category: str = None):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        pool = get_pool()
        wallet = await get_wallet(
            pool, guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
        products = await shop_service.list_products(
            pool, guild_id=interaction.guild_id,
            category=category.upper() if category else None)
        embed = ui.embed(
            "🐱 KAT COINS SHOP",
            f"Balance: **{ui.coins(wallet['balance'])}**\n"
            "Buy with `/shop-buy product:<id>` — IDs shown below.")
        if not products:
            embed.description += "\n\nNo products in this category."
        for product in products[:20]:
            stock = ("" if product.get("stock") is None
                     else f" • stock {product['stock']}")
            embed.add_field(
                name=(f"{product.get('icon') or '🎁'} "
                      f"{product['name']}"),
                value=(f"`{product.get('product_key') or product['id']}`"
                       f" • {ui.coins(product['price_coins'])}"
                       f" • {product.get('category')}{stock}\n"
                       f"{product.get('description') or ''}"),
                inline=False)
        await safe_edit_original(interaction, 
            embed=embed)

    @app_commands.command(
        name="shop-buy", description="Buy a KAT Coins shop product")
    @app_commands.guild_only()
    @app_commands.describe(product="Product ID, e.g. violet_theme")
    async def shop_buy(self, interaction, product: str):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        pool = get_pool()
        item = await shop_service.get_product(
            pool, guild_id=interaction.guild_id, identifier=product)
        if item is None:
            products = await shop_service.list_products(
                pool, guild_id=interaction.guild_id)
            names = ", ".join(
                f"`{p.get('product_key')}`" for p in products[:8])
            return await _deny(
                interaction,
                f"Product `{product}` not found. Available: {names}")
        wallet = await get_wallet(
            pool, guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
        embed = ui.embed(
            f"{item.get('icon') or '🎁'} {item['name']}",
            f"{item.get('description') or ''}\n\n"
            f"**Price:** {ui.coins(item['price_coins'])}\n"
            f"**Your balance:** {ui.coins(wallet['balance'])}\n"
            f"**Category:** {item.get('category')}\n"
            f"**Type:** {'Permanent unlock' if item.get('is_permanent') else 'Consumable'}")
        await safe_edit_original(interaction, 
            embed=embed,
            view=BuyConfirmView(item, interaction.guild_id,
                                interaction.user.id))

    @app_commands.command(
        name="inventory", description="Your KAT inventory")
    @app_commands.guild_only()
    async def inventory(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        items = await shop_service.inventory(
            get_pool(), guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
        embed = ui.embed("🎒 Your Inventory")
        if not items:
            embed.description = ("Empty — visit `/shop` to get "
                                 "cosmetics and utilities.")
        for item in items[:20]:
            embed.add_field(
                name=(f"{'✅ ' if item.get('equipped') else ''}"
                      f"{item['item_name']} ×{item['quantity']}"),
                value=(f"ID `{item['id']}` • "
                       f"{item.get('category') or ''} • "
                       f"{str(item.get('acquired_at'))[:10]}"),
                inline=False)
        embed.set_footer(
            text="Equip: /inventory-equip id:<id> • "
                 "Use token: /inventory-use id:<id>")
        await safe_edit_original(interaction, 
            embed=embed)

    @app_commands.command(
        name="inventory-equip", description="Equip a cosmetic")
    @app_commands.guild_only()
    async def inventory_equip(self, interaction, id: int):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            item = await shop_service.equip(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id,
                inventory_id=id, equip=True)
        except ValueError as exc:
            return await _deny(interaction, str(exc))
        await safe_edit_original(interaction, 
            embed=ui.success(f"Equipped {item['item_name']}",
                             "See it on `/profile`."))

    @app_commands.command(
        name="inventory-use", description="Use a consumable token")
    @app_commands.guild_only()
    async def inventory_use(self, interaction, id: int):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            item = await shop_service.use_item(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id,
                inventory_id=id)
        except ValueError as exc:
            return await _deny(interaction, str(exc))
        await safe_edit_original(interaction, 
            embed=ui.success(
                f"Used {item['item_name']}",
                "Presentation boost applied. Staff review and "
                "cooldowns still apply."))

    @app_commands.command(
        name="profile-customise",
        description="Customise your profile")
    @app_commands.guild_only()
    @app_commands.describe(
        about_me="About Me (max 300 chars)",
        theme="violet, neon, royal, dark_elite",
        is_public="Public profile?",
        wallet_visible="Show wallet publicly?")
    async def profile_customise(self, interaction,
                                about_me: str = None,
                                theme: str = None,
                                is_public: bool = None,
                                wallet_visible: bool = None):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            await profile_service.update_customisation(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id,
                about_me=about_me, theme=theme,
                is_public=is_public, wallet_visible=wallet_visible)
        except ValueError as exc:
            return await _deny(interaction, str(exc))
        await safe_edit_original(interaction, 
            embed=ui.success("Profile updated",
                             "Preview with `/profile`."))

    @app_commands.command(
        name="shop-admin",
        description="Staff: manage shop products/analytics")
    @app_commands.guild_only()
    @app_commands.describe(
        action="analytics, set-price, disable, refund",
        product="Product key", price="New price",
        purchase_id="Purchase ID for refund")
    async def shop_admin(self, interaction, action: str,
                         product: str = None, price: int = None,
                         purchase_id: int = None):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        pool = get_pool()
        member = interaction.user
        allowed = await has_permission(
            pool, guild_id=interaction.guild_id,
            user_id=member.id,
            role_ids=[r.id for r in member.roles],
            permission_key="ECONOMY_MANAGE",
            is_administrator=member.guild_permissions.administrator)
        if not allowed:
            return await _deny(
                interaction, "ECONOMY_MANAGE permission required.")
        try:
            if action == "analytics":
                stats = await shop_service.analytics(
                    pool, guild_id=interaction.guild_id)
                text = str(stats)
            elif action == "set-price" and product and price:
                item = await shop_service.get_product(
                    pool, guild_id=interaction.guild_id,
                    identifier=product)
                if not item:
                    raise ValueError("Product not found.")
                await shop_service.admin_upsert_product(
                    pool, guild_id=item.get("guild_id"),
                    product_key=item["product_key"],
                    name=item["name"], price_coins=price,
                    category=item.get("category") or "COSMETICS",
                    status=item.get("status") or "ACTIVE",
                    stock=item.get("stock"),
                    is_permanent=bool(item.get("is_permanent")),
                    description=item.get("description"))
                text = f"{item['name']} price set to {price:,}."
            elif action == "disable" and product:
                item = await shop_service.get_product(
                    pool, guild_id=interaction.guild_id,
                    identifier=product)
                if not item:
                    raise ValueError("Product not found.")
                await shop_service.admin_upsert_product(
                    pool, guild_id=item.get("guild_id"),
                    product_key=item["product_key"],
                    name=item["name"],
                    price_coins=item["price_coins"],
                    category=item.get("category") or "COSMETICS",
                    status="DISABLED", stock=item.get("stock"),
                    is_permanent=bool(item.get("is_permanent")),
                    description=item.get("description"))
                text = f"{item['name']} disabled."
            elif action == "refund" and purchase_id:
                await shop_service.refund(
                    pool, guild_id=interaction.guild_id,
                    purchase_id=purchase_id,
                    actor_discord_id=member.id)
                text = f"Purchase {purchase_id} refunded."
            else:
                raise ValueError("Unknown or incomplete action.")
        except ValueError as exc:
            return await _deny(interaction, str(exc))
        await safe_edit_original(interaction, 
            embed=ui.success("Shop admin", text))


async def setup(bot):
    await bot.add_cog(ShopUI(bot))
