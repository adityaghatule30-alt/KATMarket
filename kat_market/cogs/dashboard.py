"""Button-first KAT dashboard (V22). /menu is the main entry;
existing commands remain as compatibility shortcuts."""

import discord
from discord import app_commands
from discord.ext import commands

from kat_market import ui
from kat_market.database.connection import get_pool
from kat_market.services import catalogue as catalogue_service
from kat_market.services import shop as shop_service
from kat_market.services.economy import get_wallet
from kat_market.utils.interactions import (
    KATModal, KATView, safe_defer, safe_edit_message, safe_edit_original)


def main_embed(user):
    result = ui.embed(
        "🐱 KAT MARKET",
        f"**Welcome back, {user.display_name}!** Meow!\n"
        f"{ui.greeting()}\n"
        "Your marketplace community is ready. "
        "What are we doing today?",
        thumbnail=user.display_avatar.url if user.display_avatar
        else None)
    result.add_field(name="🛒 Trade", value="Marketplace • Shop",
                     inline=True)
    result.add_field(name="🎮 Play", value="Events • Network",
                     inline=True)
    result.add_field(name="💜 Community",
                     value="Support • Security", inline=True)
    return result


class BackView(KATView):
    def __init__(self):
        super().__init__(timeout=600)

    @discord.ui.button(label="Back", emoji="⬅️")
    async def back(self, interaction, button):
        await interaction.response.edit_message(
            embed=main_embed(interaction.user), view=MainView())

    @discord.ui.button(label="Home", emoji="🏠")
    async def home(self, interaction, button):
        await interaction.response.edit_message(
            embed=main_embed(interaction.user), view=MainView())


class SectionView(BackView):
    def __init__(self, buttons):
        super().__init__()
        for label, emoji, hint in buttons:
            btn = discord.ui.Button(label=label, emoji=emoji)

            async def callback(interaction, hint=hint):
                await interaction.response.send_message(
                    hint, ephemeral=True)

            btn.callback = callback
            self.add_item(btn)


class ShopView(BackView):
    def __init__(self, products):
        super().__init__()
        options = [
            discord.SelectOption(
                label=p["name"][:100],
                value=p.get("product_key") or str(p["id"]),
                description=f"{p['price_coins']:,} KAT Coins")
            for p in products[:25]]
        if options:
            select = discord.ui.Select(
                placeholder="Select a shop item", options=options)
            select.callback = self._selected
            self.add_item(select)

    async def _selected(self, interaction):
        await safe_defer(interaction, ephemeral=False, thinking=False)
        from kat_market.cogs.shop_ui import BuyConfirmView
        product_key = interaction.data["values"][0]
        pool = get_pool()
        item = await shop_service.get_product(
            pool, guild_id=interaction.guild_id,
            identifier=product_key)
        wallet = await get_wallet(
            pool, guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
        embed = ui.embed(
            f"{item.get('icon') or '🎁'} {item['name']}",
            f"{item.get('description') or ''}\n"
            f"**Price:** {ui.coins(item['price_coins'])}\n"
            f"**Your balance:** {ui.coins(wallet['balance'])}")
        await safe_edit_original(interaction, 
            embed=embed,
            view=BuyConfirmView(item, interaction.guild_id,
                                interaction.user.id))


class MainView(KATView):
    def __init__(self):
        super().__init__(timeout=600)

    async def _section(self, interaction, title, description,
                       buttons):
        await safe_edit_message(
            interaction, embed=ui.embed(title, description),
            view=SectionView(buttons))

    @discord.ui.button(label="Marketplace", emoji="🛒",
                       style=discord.ButtonStyle.primary, row=0)
    async def marketplace(self, interaction, button):
        await self._section(
            interaction, "🛒 Marketplace",
            "Choose a category. Selling is guided step-by-step; "
            "licence evidence stays private.",
            [("Cars", "🚗", "Open `/market` → Cars → Sell a Car."),
             ("Skins", "👕", "Open `/market` → Skins."),
             ("Houses", "🏠", "Open `/market` → Houses & Apartments."),
             ("Businesses", "🏬", "Open `/market` → Businesses."),
             ("Other Items", "📦", "Open `/market` → Other Items."),
             ("Search", "🔍", "Use `/network search` or category search."),
             ("Wishlist", "❤️", "Use `/wishlist list`."),
             ("My Listings", "📋", "Use `/market` → My Listings.")])

    @discord.ui.button(label="My Profile", emoji="👤", row=0)
    async def profile(self, interaction, button):
        await self._section(
            interaction, "👤 My Profile",
            "Your gaming identity card.",
            [("Profile Card", "🐱", "Open `/profile`."),
             ("Inventory", "🎒", "Open `/inventory`."),
             ("Achievements", "🏅", "Open `/achievements`."),
             ("Customise", "🎨", "Use `/profile-customise`.")])

    @discord.ui.button(label="KAT Coins", emoji="🪙", row=0)
    async def coins(self, interaction, button):
        await safe_defer(interaction, ephemeral=False, thinking=False)
        wallet = await get_wallet(
            get_pool(), guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
        await self._section(
            interaction, "🪙 KAT Coins",
            f"Balance: **{ui.coins(wallet['balance'])}**\n"
            f"🔥 Streak: {wallet.get('daily_streak') or 0}",
            [("Daily Reward", "🎁", "Claim with `/daily`."),
             ("Transfer", "💸", "Use `/coins transfer`."),
             ("History", "🧾", "Use `/notifications history`.")])

    @discord.ui.button(label="Shop", emoji="🛍️",
                       style=discord.ButtonStyle.success, row=1)
    async def shop(self, interaction, button):
        await safe_defer(interaction, ephemeral=False, thinking=False)
        products = await shop_service.list_products(
            get_pool(), guild_id=interaction.guild_id)
        lines = [
            f"{p.get('icon') or '🎁'} **{p['name']}** — "
            f"{ui.coins(p['price_coins'])}" for p in products[:12]]
        await safe_edit_original(interaction, 
            embed=ui.embed(
                "🛍️ KAT Coins Shop",
                "\n".join(lines) + "\n\nSelect an item below:"),
            view=ShopView(products))

    @discord.ui.button(label="Events", emoji="🎉", row=1)
    async def events(self, interaction, button):
        await safe_edit_message(
            interaction,
            embed=ui.embed(
                "🎉 Events",
                "Missions, competitions and giveaways. "
                "Tap Host an Event to create a poster."),
            view=EventsView())

    @discord.ui.button(label="Notifications", emoji="📬", row=1)
    async def notifications(self, interaction, button):
        await self._section(
            interaction, "📬 Notifications",
            "Control your DMs.",
            [("Preferences", "🔔",
              "Open `/notifications preferences`."),
             ("History", "📬", "Open `/notifications history`.")])

    @discord.ui.button(label="KAT Network", emoji="🌐", row=2)
    async def network(self, interaction, button):
        await self._section(
            interaction, "🌐 KAT Network",
            "Listings across connected servers.",
            [("Browse", "🔍", "Use `/network browse`."),
             ("Search", "🔎", "Use `/network search`."),
             ("My Inquiries", "📨", "Use `/network inquiries`.")])

    @discord.ui.button(label="Community & Help", emoji="💜", row=2)
    async def community(self, interaction, button):
        await safe_edit_message(
            interaction,
            embed=ui.embed(
                "💜 Community & Donations",
                "Support KAT with real-cash UPI or game-cash "
                "donations. Separate leaderboards, staff-"
                "verified only."),
            view=DonateView())


    @discord.ui.button(label="Security", emoji="🛡️", row=2)
    async def security(self, interaction, button):
        await safe_edit_message(
            interaction,
            embed=ui.embed(
                "🛡️ Security Center",
                "Report scams safely. A report is not proof "
                "of guilt — only staff-confirmed cases are "
                "public. Subscribe to get 🚨 scammer alert "
                "DMs for confirmed cases."),
            view=SecurityAlertsView())

    @discord.ui.button(label="KAT LIFE", emoji="🎮", row=3)
    async def kat_life(self, interaction, button):
        await self._section(
            interaction, "🎮 KAT LIFE",
            "Daily quests, weekly challenges, seasons, "
            "collections and leaderboards. Browse. Play. "
            "Trade. Collect. Compete. Repeat.",
            [("Daily Quests", "🎯",
              "Browse 5 listings, view 3 catalogue cars, "
              "wishlist a vehicle, read the safety guide."),
             ("Achievements", "🏆",
              "Use `/achievements` (or dashboard)."),
             ("Leaderboards", "📊",
              "Verified trades and contributions only.")])

    @discord.ui.button(label="Help", emoji="📚", row=2)
    async def help_section(self, interaction, button):
        await self._section(
            interaction, "📚 Help",
            "Open → Select → Fill → Preview → Confirm → Done.",
            [("Guide", "📖", "Open `/guide`."),
             ("Find a Record", "🔍",
              "Use `/find record_id:KAT-DEAL-000001`."),
             ("Apply for Server", "🌐", "Use `/apply`.")])


class AddVehicleModal(KATModal,
                      title="Add Vehicle to Catalogue"):
    vehicle_name = discord.ui.TextInput(
        label="Vehicle name", placeholder="e.g. BMW M5",
        required=True, max_length=160)
    state_price = discord.ui.TextInput(
        label="Vehicle's official state price",
        placeholder="e.g. 1500000", required=True)
    alias = discord.ui.TextInput(
        label="Alias (optional)", required=False, max_length=160)
    image_label = discord.ui.Label(
        text="Reference car image (required)",
        description="Shared catalogue image, not ownership proof.",
        component=discord.ui.FileUpload(required=True,
                                        max_values=1))

    async def on_submit(self, interaction):
        await safe_defer(interaction, ephemeral=True,
                                         thinking=True)
        try:
            price = int(str(self.state_price.value).replace(",", ""))
            if price <= 0:
                raise ValueError("State price must be positive.")
            uploads = self.image_label.component.values
            if not uploads:
                raise ValueError("Reference image is required.")
            attachment = uploads[0]
            pool = get_pool()
            entry, conflict = await catalogue_service.\
                get_or_create_catalogue(
                    pool, guild_id=interaction.guild_id,
                    name=str(self.vehicle_name.value),
                    state_price=price,
                    actor_discord_id=interaction.user.id)
            if conflict:
                entry = await catalogue_service.\
                    staff_correct_catalogue(
                        pool, guild_id=interaction.guild_id,
                        catalogue_id=entry["id"],
                        actor_discord_id=interaction.user.id,
                        state_price=price)
            if self.alias.value:
                await catalogue_service.add_alias(
                    pool, guild_id=interaction.guild_id,
                    catalogue_id=entry["id"],
                    alias=str(self.alias.value),
                    actor_discord_id=interaction.user.id)
            entry = await catalogue_service.set_reference_image(
                pool, catalogue_id=entry["id"],
                guild_id=interaction.guild_id,
                filename=attachment.filename,
                content_type=attachment.content_type,
                data=await attachment.read(),
                actor_discord_id=interaction.user.id)
        except (ValueError, TypeError) as exc:
            await interaction.followup.send(
                embed=ui.error("Could not add vehicle", str(exc)),
                ephemeral=True)
            return
        await interaction.followup.send(
            embed=ui.success(
                "Vehicle added 🚗",
                f"**#{entry['id']} {entry['name']}** — "
                f"reference image saved permanently."),
            ephemeral=True)


class CatalogueView(BackView):
    @discord.ui.button(label="Add Vehicle", emoji="➕",
                       style=discord.ButtonStyle.success)
    async def add(self, interaction, button):
        await interaction.response.send_modal(AddVehicleModal())

    @discord.ui.button(label="Browse Catalogue", emoji="📖")
    async def browse(self, interaction, button):
        await safe_defer(interaction, ephemeral=False, thinking=False)
        rows = await catalogue_service.search_catalogue(
            get_pool(), guild_id=interaction.guild_id, query="")
        lines = [
            f"**#{r['id']} {r['name']}** — "
            f"${int(r['state_price']):,}" if r.get("state_price")
            else f"**#{r['id']} {r['name']}**"
            for r in rows]
        await safe_edit_original(interaction, 
            embed=ui.embed("📖 Vehicle Catalogue",
                           "\n".join(lines)
                           or "No vehicles yet."),
            view=CatalogueView())


class HostEventModal(KATModal, title="🎉 Host an Event"):
    event_title = discord.ui.TextInput(
        label="Event title", placeholder="e.g. Grand Car Meet 2027",
        max_length=120)
    event_type = discord.ui.TextInput(
        label="Type: CAR_MEET / RACING / GIVEAWAY / AUCTION / "
              "COMPETITION / HOUSE_TOUR / OTHER",
        placeholder="CAR_MEET", max_length=32)
    starts = discord.ui.TextInput(
        label="Date & time (IST) YYYY-MM-DD HH:MM",
        placeholder="2027-01-15 18:00", max_length=32)
    location = discord.ui.TextInput(
        label="In-game location",
        placeholder="e.g. Airport parking, Server 2",
        max_length=160)
    description = discord.ui.TextInput(
        label="Description, rules & prizes",
        style=discord.TextStyle.paragraph, max_length=1000)
    banner = discord.ui.Label(
        text="Event banner image",
        component=discord.ui.FileUpload(
            required=False, max_values=1))

    async def on_submit(self, interaction):
        from datetime import datetime, timedelta, timezone
        from kat_market.services import events as event_service
        await safe_defer(interaction, ephemeral=True)
        raw_type = str(self.event_type).strip().upper()
        type_map = {"RACING": "COMPETITION",
                    "COMMUNITY": "OTHER"}
        event_type = type_map.get(raw_type, raw_type)
        try:
            naive = datetime.strptime(
                str(self.starts).strip(), "%Y-%m-%d %H:%M")
            starts_at = naive.replace(
                tzinfo=timezone(timedelta(hours=5, minutes=30)))
            event = await event_service.create_event(
                get_pool(), guild_id=interaction.guild_id,
                host_discord_id=interaction.user.id,
                event_type=event_type,
                title=str(self.event_title),
                starts_at=starts_at,
                description=str(self.description),
                location=str(self.location))
        except Exception as exc:
            return await safe_edit_original(
                interaction,
                embed=ui.error("Could not create event", str(exc)))
        banner_note = ""
        files = self.banner.component.values
        if files:
            banner_note = ("\n🖼️ Banner received — staff will "
                           "attach it to the poster on approval.")
        await safe_edit_original(
            interaction,
            embed=ui.success(
                "🎉 Event submitted for approval!",
                f"**{event['title']}**\n"
                f"Event ID: `KAT-EVENT-{event['id']:06d}`\n"
                f"📍 {event.get('location')}\n"
                f"🕐 <t:{int(starts_at.timestamp())}:F>\n"
                "Status: PENDING_REVIEW — central staff will "
                "approve and publish your poster."
                + banner_note))


class EventsView(BackView):
    @discord.ui.button(label="Host an Event", emoji="🎉",
                       style=discord.ButtonStyle.success)
    async def host(self, interaction, button):
        await interaction.response.send_modal(HostEventModal())

    @discord.ui.button(label="Upcoming Events", emoji="📅")
    async def upcoming(self, interaction, button):
        await safe_defer(interaction, ephemeral=False)
        from kat_market.services import events as event_service
        try:
            rows = await event_service.list_events(
                get_pool(), guild_id=interaction.guild_id)
        except Exception:
            rows = []
        lines = [f"🎉 **{r['title']}** — {r.get('status')}"
                 for r in rows[:10]]
        await safe_edit_original(
            interaction,
            embed=ui.embed("📅 Upcoming Events",
                           "\n".join(lines)
                           or "No events yet. Host one!"),
            view=EventsView())


class SecurityAlertsView(BackView):
    @discord.ui.button(label="Subscribe to Scammer Alerts",
                       emoji="🚨",
                       style=discord.ButtonStyle.success)
    async def subscribe(self, interaction, button):
        await safe_defer(interaction, ephemeral=False)
        async with get_pool().acquire() as conn:
            await conn.execute(
                "INSERT INTO security_alert_subscribers "
                "(user_discord_id, guild_id) VALUES ($1,$2) "
                "ON CONFLICT (user_discord_id) DO NOTHING",
                str(interaction.user.id),
                str(interaction.guild_id))
        await safe_edit_original(
            interaction,
            embed=ui.success(
                "Subscribed 🚨",
                "You'll get a DM when staff confirm a "
                "scammer. One alert per case, no spam."),
            view=SecurityAlertsView())

    @discord.ui.button(label="Scammer List", emoji="⛔")
    async def scammer_list(self, interaction, button):
        await safe_defer(interaction, ephemeral=False)
        try:
            rows = await get_pool().fetch(
                "SELECT * FROM scammer_registry WHERE "
                "status='CONFIRMED' ORDER BY confirmed_at DESC "
                "LIMIT 15")
        except Exception:
            rows = []
        lines = [
            f"⛔ `KAT-REG-{r['id']:06d}` "
            f"<@{r['accused_discord_id']}> — {r['category']} "
            f"(Case KAT-CASE-{r['case_id']:06d})"
            for r in rows]
        await safe_edit_original(
            interaction,
            embed=ui.embed(
                "⛔ Confirmed Scammer Registry",
                "\n".join(lines)
                or "No confirmed entries. Reports alone "
                   "never appear here."),
            view=SecurityAlertsView())

    @discord.ui.button(label="Unsubscribe", emoji="🔕")
    async def unsubscribe(self, interaction, button):
        await safe_defer(interaction, ephemeral=False)
        async with get_pool().acquire() as conn:
            await conn.execute(
                "DELETE FROM security_alert_subscribers "
                "WHERE user_discord_id=$1",
                str(interaction.user.id))
        await safe_edit_original(
            interaction,
            embed=ui.info("Unsubscribed",
                          "Scammer alert DMs off."),
            view=SecurityAlertsView())


class DonateView(BackView):
    async def _qr(self, interaction, amount):
        await safe_defer(interaction, ephemeral=False)
        from kat_market.services import donations as don
        import io as _io
        try:
            png = don.upi_qr_png(amount)
            uri = don.upi_uri(amount)
        except Exception as exc:
            return await safe_edit_original(
                interaction, embed=ui.error(
                    "Donations unavailable", str(exc)),
                view=DonateView())
        embed = ui.embed(
            f"💜 Donate ₹{amount} to KAT Market",
            f"Scan with any UPI app, or pay to "
            f"`{don.upi_id()}`.\n"
            "After paying, submit your UTR via Community → "
            "Donate so staff can verify. Screenshot alone "
            "does not confirm payment.",
            image="attachment://kat-upi-qr.png")
        await interaction.edit_original_response(
            embed=embed, view=DonateView(),
            attachments=[discord.File(
                _io.BytesIO(png), filename="kat-upi-qr.png")])

    @discord.ui.button(label="Donate ₹10", emoji="💜")
    async def d10(self, interaction, button):
        await self._qr(interaction, 10)

    @discord.ui.button(label="Donate ₹50", emoji="💜")
    async def d50(self, interaction, button):
        await self._qr(interaction, 50)

    @discord.ui.button(label="Donate ₹100", emoji="💜",
                       style=discord.ButtonStyle.success)
    async def d100(self, interaction, button):
        await self._qr(interaction, 100)

    @discord.ui.button(label="Leaderboards", emoji="🏆")
    async def boards(self, interaction, button):
        await safe_defer(interaction, ephemeral=False)
        from kat_market.services import donations as don
        inr = await don.leaderboard(get_pool(), kind="INR")
        gc = await don.leaderboard(get_pool(), kind="GC")
        def fmt(rows, unit):
            return "\n".join(
                f"{i+1}. <@{r['donor_discord_id']}> — "
                f"{int(r['total']):,} {unit}"
                for i, r in enumerate(rows)) or "No confirmed donations yet."
        embed = ui.embed("🏆 Donation Leaderboards",
                         "Confirmed donations only.")
        embed.add_field(name="💜 Real Cash (INR)",
                        value=fmt(inr, "INR"), inline=False)
        embed.add_field(name="🎮 Game Cash (GC)",
                        value=fmt(gc, "GC"), inline=False)
        await safe_edit_original(
            interaction, embed=embed, view=DonateView())


class Dashboard(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(
        name="kat", description="🐱 KAT Market dashboard")
    @app_commands.guild_only()
    async def kat_dashboard(self, interaction):
        await interaction.response.send_message(
            embed=main_embed(interaction.user), view=MainView(),
            ephemeral=True)

    @app_commands.command(
        name="menu", description="🐱 KAT Market main menu")
    @app_commands.guild_only()
    async def menu(self, interaction):
        await interaction.response.send_message(
            embed=main_embed(interaction.user), view=MainView(),
            ephemeral=True)

    @app_commands.command(
        name="catalogue-dashboard",
        description="🚗 Catalogue dashboard")
    @app_commands.guild_only()
    async def catalogue_dashboard(self, interaction):
        await interaction.response.send_message(
            embed=ui.embed(
                "🚗 Vehicle Catalogue",
                "Add, browse and manage reference vehicles."),
            view=CatalogueView(), ephemeral=True)


async def setup(bot):
    await bot.add_cog(Dashboard(bot))
