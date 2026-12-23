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
    result.set_author(name="🐱 KAT Market • Premium")
    result.add_field(
        name="🛒 Trade",
        value="Marketplace • Sell • Shop • Coins", inline=True)
    result.add_field(
        name="🎮 Play",
        value="Events • KAT LIFE • Network", inline=True)
    result.add_field(
        name="💜 Community",
        value="Middleman • Security • Donations", inline=True)
    result.add_field(
        name="Status", value="🟢 All systems ready",
        inline=False)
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
    """Buttons run real in-dashboard handlers (V45) — no dead
    hints pointing at removed shortcut commands."""

    def __init__(self, buttons):
        super().__init__()
        for label, emoji, handler in buttons:
            btn = discord.ui.Button(label=label, emoji=emoji)

            async def callback(interaction, handler=handler):
                await handler(interaction)

            btn.callback = callback
            self.add_item(btn)


MARKET_CATEGORIES = [
    ("CAR", "Cars", "🚗"),
    ("SKIN", "Skins", "👕"),
    ("PROPERTY", "Houses", "🏠"),
    ("BUSINESS", "Businesses", "🏢"),
    ("OTHER", "Other Items", "📦"),
]


def marketplace_embed():
    result = ui.embed(
        "🛒 Marketplace",
        "Browse vehicles, skins, properties and other "
        "items, or manage your own listings.")
    result.set_footer(
        text="🐈 KAT Market • Premium Gaming Marketplace")
    return result


class MarketplaceBackView(KATView):
    """Subpage nav: Back to marketplace + Home (V58)."""

    def __init__(self, show_catalogue=False):
        super().__init__(timeout=600)
        if show_catalogue:
            btn = discord.ui.Button(
                label="Vehicle Catalogue", emoji="🚗", row=0)

            async def _cat(interaction):
                await catalogue_menu(interaction)
            btn.callback = _cat
            self.add_item(btn)

    @discord.ui.button(label="Back", emoji="⬅️", row=1)
    async def back(self, interaction, button):
        await interaction.response.edit_message(
            embed=marketplace_embed(), view=MarketplaceView())

    @discord.ui.button(label="Home", emoji="🏠", row=1)
    async def home(self, interaction, button):
        await interaction.response.edit_message(
            embed=main_embed(interaction.user), view=MainView())


class CategorySelect(discord.ui.Select):
    def __init__(self):
        super().__init__(
            placeholder="Choose a marketplace category",
            min_values=1, max_values=1, row=0,
            options=[
                discord.SelectOption(
                    label=label, value=code, emoji=emoji)
                for code, label, emoji in MARKET_CATEGORIES])

    async def callback(self, interaction):
        code = self.values[0]
        label = next(
            label for c, label, _ in MARKET_CATEGORIES
            if c == code)
        await browse_category(interaction, code, label)


class MarketplaceView(KATView):
    """Clean marketplace screen (V58): one select + rows."""

    def __init__(self):
        super().__init__(timeout=600)
        self.add_item(CategorySelect())

    @discord.ui.button(label="Sell an Item", emoji="💰",
                       style=discord.ButtonStyle.success,
                       row=1)
    async def sell(self, interaction, button):
        await sell_menu(interaction)

    @discord.ui.button(label="Search", emoji="🔎", row=1)
    async def search(self, interaction, button):
        await interaction.response.send_modal(SearchModal())

    @discord.ui.button(label="Wishlist", emoji="❤️", row=2)
    async def wishlist_btn(self, interaction, button):
        await wishlist(interaction)

    @discord.ui.button(label="My Listings", emoji="📋",
                       row=2)
    async def my_listings_btn(self, interaction, button):
        await my_listings(interaction)

    @discord.ui.button(label="Home", emoji="🏠", row=3)
    async def home(self, interaction, button):
        await interaction.response.edit_message(
            embed=main_embed(interaction.user), view=MainView())


async def show(interaction, title, body, view=None):
    await safe_defer(interaction, ephemeral=False, thinking=False)
    await safe_edit_original(
        interaction, embed=ui.embed(title, body[:3900]),
        view=view or BackView())


def _money(value):
    return f"${int(value or 0):,}"


async def browse_category(interaction, category, label):
    pool = get_pool()
    if category == "CAR":
        rows = await pool.fetch(
            "SELECT id, car_name AS title, asking_price, "
            "seller_discord_id FROM vehicle_listings "
            "WHERE guild_id=$1 AND status='APPROVED' "
            "ORDER BY id DESC LIMIT 15",
            str(interaction.guild_id))
    else:
        rows = await pool.fetch(
            "SELECT id, title, asking_price, seller_discord_id "
            "FROM marketplace_listings WHERE guild_id=$1 "
            "AND category=$2 AND status='APPROVED' "
            "ORDER BY id DESC LIMIT 15",
            str(interaction.guild_id), category)
    lines = [
        f"**#{r['id']} {r['title']}** — {_money(r['asking_price'])}"
        f" • seller <@{r['seller_discord_id']}>"
        for r in rows]
    await show(
        interaction, f"🛒 {label}",
        "\n".join(lines) or
        "No approved listings yet. Be the first seller!",
        view=MarketplaceBackView(
            show_catalogue=(category == "CAR")))


async def sell_menu(interaction):
    """Open the existing category sell panels from /kat (V46).

    Five-command mode removes /market, so without this the
    dashboard could browse but never sell. Reuses MarketView ->
    CarsMenu/CategoryMenu, so listing fields, evidence upload
    and staff approval stay exactly as already built."""
    from kat_market.cogs.marketplace import MarketView
    await interaction.response.send_message(
        embed=ui.embed(
            "💰 Sell on KAT Market",
            "Choose a category, then tap Sell. "
            "Licence evidence stays private to staff."),
        view=MarketView(), ephemeral=True)


async def catalogue_menu(interaction):
    """Open the existing vehicle catalogue from /kat (V47);
    /catalogue-dashboard is removed in five-command mode."""
    await interaction.response.send_message(
        embed=ui.embed(
            "🚗 Vehicle Catalogue",
            "Add, browse and manage reference vehicles."),
        view=CatalogueView(), ephemeral=True)


class AskAiModal(KATModal, title="🤖 Ask KAT AI"):
    """Dashboard entry (V47): /ask is removed in five-command
    mode and mentions need the Message Content intent, so this
    reuses the same read-only ask_kat service."""

    question = discord.ui.TextInput(
        label="Your question", style=discord.TextStyle.paragraph,
        max_length=500)

    async def on_submit(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        from kat_market.ai.companion import ask_kat
        try:
            reply = await ask_kat(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id,
                channel_id=interaction.channel_id,
                question=str(self.question.value))
        except ValueError as error:
            await interaction.followup.send(
                f"🤖 {error}", ephemeral=True)
            return
        await interaction.followup.send(
            reply[:1900], ephemeral=True)


class RulesAnswerView(KATView):
    def __init__(self, hits):
        super().__init__(timeout=600)
        self.hits = hits

    @discord.ui.button(label="View Original Rule",
                       emoji="📜")
    async def original(self, interaction, button):
        text = "\n\n".join(
            f"**{h['rule_number']}** {h['content']}"
            + (f" | {h['punishment']}"
               if h["punishment"] else "")
            for h in self.hits) or "No rule found."
        await interaction.response.send_message(
            text[:1900], ephemeral=True)

    @discord.ui.button(label="Ask Another Question",
                       emoji="❓")
    async def another(self, interaction, button):
        await interaction.response.send_modal(
            AskRulesModal())


class AskRulesModal(KATModal, title="📚 Ask Server Rules"):
    question = discord.ui.TextInput(
        label="Your rules question",
        style=discord.TextStyle.paragraph, max_length=500,
        placeholder="e.g. Can I rob someone in a Green Zone?")

    async def on_submit(self, interaction):
        await safe_defer(interaction, ephemeral=True,
                         thinking=True)
        from kat_market.services.rules import answer_question
        answer, hits = await answer_question(
            get_pool(), guild_id=interaction.guild_id,
            question=str(self.question.value))
        await interaction.followup.send(
            embed=ui.embed("📚 Server Rules", answer[:3900]),
            view=RulesAnswerView(hits), ephemeral=True)


async def my_listings(interaction):
    pool = get_pool()
    cars = await pool.fetch(
        "SELECT id, car_name AS title, asking_price, status "
        "FROM vehicle_listings WHERE guild_id=$1 "
        "AND seller_discord_id=$2 ORDER BY id DESC LIMIT 10",
        str(interaction.guild_id), str(interaction.user.id))
    others = await pool.fetch(
        "SELECT id, title, asking_price, status, category "
        "FROM marketplace_listings WHERE guild_id=$1 "
        "AND seller_discord_id=$2 ORDER BY id DESC LIMIT 10",
        str(interaction.guild_id), str(interaction.user.id))
    lines = [f"🚗 **#{r['id']} {r['title']}** — "
             f"{_money(r['asking_price'])} • {r['status']}"
             for r in cars]
    lines += [f"📦 **#{r['id']} {r['title']}** ({r['category']})"
              f" — {_money(r['asking_price'])} • {r['status']}"
              for r in others]
    await show(interaction, "📋 My Listings",
               "\n".join(lines) or "You have no listings yet.",
               view=MarketplaceBackView())


async def wishlist(interaction):
    rows = await get_pool().fetch(
        "SELECT query_text, max_price, expires_at FROM "
        "wishlist_entries WHERE guild_id=$1 "
        "AND user_discord_id=$2 AND status='ACTIVE' "
        "ORDER BY id DESC LIMIT 15",
        str(interaction.guild_id), str(interaction.user.id))
    lines = [f"❤️ **{r['query_text']}**"
             + (f" — max {_money(r['max_price'])}"
                if r["max_price"] else "")
             for r in rows]
    await show(interaction, "❤️ Wishlist",
               "\n".join(lines) or
               "Wishlist is empty. Search the catalogue and "
               "add a vehicle you want.",
               view=MarketplaceBackView())


class SearchModal(KATModal, title="🔍 Search KAT Market"):
    query = discord.ui.TextInput(
        label="What are you looking for?",
        placeholder="e.g. BMW", max_length=80)
    category = discord.ui.TextInput(
        label="Category (optional)",
        placeholder="Cars / Skins / Houses / Businesses / Other",
        required=False, max_length=20)

    async def on_submit(self, interaction):
        q = str(self.query.value).strip()
        cat_raw = str(self.category.value or "").strip().lower()
        cat_map = {"cars": "CAR", "car": "CAR",
                   "skins": "SKIN", "skin": "SKIN",
                   "houses": "PROPERTY", "house": "PROPERTY",
                   "businesses": "BUSINESS",
                   "business": "BUSINESS", "other": "OTHER"}
        cat = cat_map.get(cat_raw)
        pool = get_pool()
        cars = []
        if cat in (None, "CAR"):
            cars = await pool.fetch(
                "SELECT id, car_name AS title, asking_price "
                "FROM vehicle_listings WHERE guild_id=$1 "
                "AND status='APPROVED' AND car_name ILIKE $2 "
                "LIMIT 10", str(interaction.guild_id),
                f"%{q}%")
        others = []
        if cat != "CAR":
            if cat:
                others = await pool.fetch(
                    "SELECT id, title, asking_price FROM "
                    "marketplace_listings WHERE guild_id=$1 "
                    "AND category=$3 AND status='APPROVED' "
                    "AND title ILIKE $2 LIMIT 10",
                    str(interaction.guild_id), f"%{q}%", cat)
            else:
                others = await pool.fetch(
                    "SELECT id, title, asking_price FROM "
                    "marketplace_listings WHERE guild_id=$1 "
                    "AND status='APPROVED' AND title ILIKE $2 "
                    "LIMIT 10", str(interaction.guild_id),
                    f"%{q}%")
        lines = [f"**#{r['id']} {r['title']}** — "
                 f"{_money(r['asking_price'])}"
                 for r in list(cars) + list(others)]
        await show(interaction, f"🔎 Results for “{q}”",
                   "\n".join(lines) or "No matches found.",
                   view=MarketplaceBackView())


async def profile_card(interaction):
    from kat_market.services.profile import profile_data
    data = await profile_data(
        get_pool(), guild_id=interaction.guild_id,
        user_discord_id=interaction.user.id)
    w, st = data["wallet"], data["stats"]
    body = (
        f"🪙 Balance: **{ui.coins(w.get('balance') or 0)}**\n"
        f"⭐ XP: {w.get('xp') or 0} • "
        f"🤝 Reputation: {w.get('reputation') or 0}\n"
        f"📋 Active listings: {st['active_listings']}\n"
        f"✅ Verified sales: {st['verified_sales']} • "
        f"purchases: {st['verified_purchases']}\n"
        f"🎉 Events attended: {st['events_attended']} • "
        f"hosted: {st['events_hosted']}\n"
        f"❤️ Wishlist: {st['wishlist']} • "
        f"🎒 Inventory items: {st['inventory_items']}")
    if data["badges"]:
        body += "\n🏅 Badges: " + ", ".join(data["badges"])
    await show(interaction,
               f"👤 {interaction.user.display_name}", body)


async def inventory_view(interaction):
    from kat_market.services.economy import inventory
    rows = await inventory(
        get_pool(), guild_id=interaction.guild_id,
        user_discord_id=interaction.user.id)
    lines = [f"🎒 **{r.get('item_name') or r.get('product_key')}"
             f"** ×{r.get('quantity') or 1}" for r in rows]
    await show(interaction, "🎒 Inventory",
               "\n".join(lines) or
               "Empty. Visit the Shop to spend KAT Coins!")


async def achievements_view(interaction):
    from kat_market.services import experience
    from kat_market.services.profile import profile_data
    data = await profile_data(
        get_pool(), guild_id=interaction.guild_id,
        user_discord_id=interaction.user.id)
    await experience.check_achievements(
        get_pool(), guild_id=interaction.guild_id,
        user_discord_id=interaction.user.id, stats=data["stats"])
    rows = await experience.achievements(
        get_pool(), guild_id=interaction.guild_id,
        user_discord_id=interaction.user.id)
    lines = [
        f"{'🏆' if r.get('unlocked_at') else '🔒'} "
        f"**{r.get('name') or r['achievement_key']}**"
        for r in rows]
    await show(interaction, "🏅 Achievements",
               "\n".join(lines) or "No achievements yet.")


class CustomiseModal(KATModal, title="🎨 Customise Profile"):
    title_text = discord.ui.TextInput(
        label="Profile title (optional)", required=False,
        max_length=60)
    about = discord.ui.TextInput(
        label="About me (optional)", required=False,
        style=discord.TextStyle.paragraph, max_length=300)

    async def on_submit(self, interaction):
        from kat_market.services.profile import update_customisation
        await safe_defer(interaction, ephemeral=False)
        try:
            await update_customisation(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id,
                title=str(self.title_text.value) or None,
                about_me=str(self.about.value) or None)
        except ValueError as exc:
            return await safe_edit_original(
                interaction, embed=ui.error("Customise", str(exc)),
                view=BackView())
        await safe_edit_original(
            interaction,
            embed=ui.success("Profile updated 🎨",
                             "Your customisation is saved."),
            view=BackView())


async def daily_claim(interaction):
    from kat_market.services.economy import claim_daily
    await safe_defer(interaction, ephemeral=False, thinking=False)
    try:
        result = await claim_daily(
            get_pool(), guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
    except ValueError as exc:
        return await safe_edit_original(
            interaction,
            embed=ui.info("🎁 Daily Reward", str(exc)),
            view=BackView())
    wallet = await get_wallet(
        get_pool(), guild_id=interaction.guild_id,
        user_discord_id=interaction.user.id)
    await safe_edit_original(
        interaction,
        embed=ui.success(
            "🎁 Daily Reward claimed!",
            f"+**{ui.coins(result['amount'])}**\n"
            f"🔥 Streak: {result['streak']} day(s)\n"
            f"🪙 New balance: **{ui.coins(wallet['balance'])}**"),
        view=BackView())


class TransferModal(KATModal, title="💸 Transfer KAT Coins"):
    receiver = discord.ui.TextInput(
        label="Receiver Discord user ID",
        placeholder="Right-click user → Copy User ID",
        max_length=25)
    amount = discord.ui.TextInput(
        label="Amount of KAT Coins", placeholder="e.g. 50",
        max_length=12)

    async def on_submit(self, interaction):
        from kat_market.services.economy import transfer
        import secrets as _secrets
        await safe_defer(interaction, ephemeral=False)
        try:
            receiver_id = int(str(self.receiver.value).strip())
            amount = int(str(self.amount.value).replace(",", ""))
            await transfer(
                get_pool(), guild_id=interaction.guild_id,
                sender_id=interaction.user.id,
                receiver_id=receiver_id, amount=amount,
                idempotency_key=(
                    f"dash:{interaction.user.id}:"
                    f"{_secrets.token_hex(8)}"))
        except (ValueError, TypeError) as exc:
            return await safe_edit_original(
                interaction,
                embed=ui.error("Transfer failed", str(exc)),
                view=BackView())
        await safe_edit_original(
            interaction,
            embed=ui.success(
                "💸 Transfer complete",
                f"Sent **{ui.coins(amount)}** to "
                f"<@{receiver_id}>."),
            view=BackView())


async def coin_history(interaction):
    from kat_market.services.economy import ledger_history
    rows = await ledger_history(
        get_pool(), guild_id=interaction.guild_id,
        user_discord_id=interaction.user.id)
    lines = [
        f"{'➕' if int(r['amount']) >= 0 else '➖'} "
        f"**{int(r['amount']):,}** • {r['entry_type']}"
        + (f" • {r['note']}" if r.get("note") else "")
        for r in rows]
    await show(interaction, "🧾 Coin History",
               "\n".join(lines) or "No transactions yet.")


async def notif_prefs(interaction):
    from kat_market.services import notifications as notif
    prefs = await notif.preferences(
        get_pool(), guild_id=interaction.guild_id,
        user_discord_id=interaction.user.id)
    lines = [f"{'🔔' if v['discord_dm'] else '🔕'} {k}"
             for k, v in prefs.items()]
    await show(interaction, "🔔 Notification Preferences",
               "\n".join(lines))


async def notif_history(interaction):
    from kat_market.services import notifications as notif
    rows = await notif.history(
        get_pool(), user_discord_id=interaction.user.id)
    lines = [f"📬 **{r.get('title') or 'Notification'}** — "
             f"{r.get('delivery_status') or ''}" for r in rows]
    await show(interaction, "📬 Notification History",
               "\n".join(lines) or "No notifications yet.")


async def network_browse(interaction):
    from kat_market.services import network as net
    rows = await net.search(get_pool(), limit=15)
    lines = [f"🌐 **{r['title']}** — {_money(r['asking_price'])}"
             f" • {r.get('origin_guild_name') or 'partner'}"
             for r in rows]
    await show(interaction, "🌐 KAT Network",
               "\n".join(lines) or
               "No network listings yet. Servers must join "
               "and share listings first.")


class NetworkSearchModal(KATModal, title="🔎 Network Search"):
    query = discord.ui.TextInput(
        label="Search all connected servers", max_length=80)

    async def on_submit(self, interaction):
        from kat_market.services import network as net
        rows = await net.search(
            get_pool(), query=str(self.query.value).strip())
        lines = [f"🌐 **{r['title']}** — "
                 f"{_money(r['asking_price'])}" for r in rows]
        await show(interaction, "🔎 Network Results",
                   "\n".join(lines) or "No matches found.")


async def my_inquiries(interaction):
    from kat_market.services import network as net
    rows = await net.list_inquiries(
        get_pool(), discord_id=interaction.user.id)
    lines = [f"📨 **{r.get('title') or r.get('public_id')}** — "
             f"{r.get('status')}" for r in rows]
    await show(interaction, "📨 My Inquiries",
               "\n".join(lines) or "No inquiries yet.")


async def quests_view(interaction):
    pool = get_pool()
    rows = await pool.fetch(
        "SELECT q.title, q.target_count, q.xp_reward, "
        "COALESCE(p.progress,0) AS progress FROM life_quests q "
        "LEFT JOIN life_quest_progress p "
        "ON p.quest_key=q.quest_key AND p.guild_id=$1 "
        "AND p.discord_user_id=$2 "
        "AND p.period_key=TO_CHAR(NOW(),'YYYY-MM-DD') "
        "WHERE q.is_enabled=TRUE ORDER BY q.quest_key",
        str(interaction.guild_id), str(interaction.user.id))
    lines = [f"🎯 **{r['title']}** — {r['progress']}/"
             f"{r['target_count']} • +{r['xp_reward']} XP"
             for r in rows]
    await show(interaction, "🎯 Daily Quests",
               "\n".join(lines) or "No quests configured.")


async def leaderboards_view(interaction):
    rows = await get_pool().fetch(
        "SELECT discord_user_id, balance, xp FROM coin_wallets "
        "WHERE guild_id=$1 ORDER BY xp DESC, balance DESC "
        "LIMIT 10", str(interaction.guild_id))
    lines = [f"{i+1}. <@{r['discord_user_id']}> — "
             f"⭐ {r['xp'] or 0} XP • {ui.coins(r['balance'])}"
             for i, r in enumerate(rows)]
    await show(interaction, "📊 Leaderboard",
               "\n".join(lines) or "No members ranked yet.")


async def guide_view(interaction):
    await show(
        interaction, "📖 KAT Guide",
        "**Trade safely:**\n"
        "1️⃣ Browse Marketplace or Network listings.\n"
        "2️⃣ Selling? Licence screenshot stays private — "
        "only staff see it.\n"
        "3️⃣ Staff approve before any listing goes public.\n"
        "4️⃣ Big deal? 🤝 Middleman → Request a Middleman.\n"
        "5️⃣ Report scams in 🛡️ Security → Report a Scam — a report is not "
        "proof; only staff-confirmed cases are public.\n\n"
        "🎁 Claim Daily Reward in KAT Coins every day to "
        "grow your streak!")


class FindModal(KATModal, title="🔍 Find a Record"):
    record_id = discord.ui.TextInput(
        label="Record ID",
        placeholder="e.g. KAT-DEAL-000001", max_length=40)

    async def on_submit(self, interaction):
        rid = str(self.record_id.value).strip().upper()
        row = None
        try:
            row = await get_pool().fetchrow(
                "SELECT * FROM central_records WHERE "
                "public_id=$1", rid)
        except Exception:
            row = None
        if not row:
            return await show(
                interaction, "🔍 Find a Record",
                f"No public record found for `{rid}`.")
        await show(
            interaction, f"🔍 {rid}",
            f"Type: {row.get('record_type')}\n"
            f"Status: {row.get('status')}\n"
            f"{row.get('title') or ''}")


class ApplyModal(KATModal, title="🌐 Apply Your Server"):
    server_name = discord.ui.TextInput(
        label="Your Discord server name", max_length=100)
    reason = discord.ui.TextInput(
        label="Why join KAT Market?",
        style=discord.TextStyle.paragraph, max_length=500)

    async def on_submit(self, interaction):
        from kat_market.services.access_control import (
            apply_for_server)
        await safe_defer(interaction, ephemeral=False)
        try:
            row = await apply_for_server(
                get_pool(),
                applicant_discord_id=interaction.user.id,
                applicant_username=str(interaction.user),
                guild_id=interaction.guild_id,
                guild_name=str(self.server_name.value),
                description=str(self.reason.value),
                purpose="Join KAT Market network")
            app = row["id"] if isinstance(row, dict) else row
        except Exception as exc:
            return await safe_edit_original(
                interaction,
                embed=ui.error("Application failed", str(exc)),
                view=BackView())
        await safe_edit_original(
            interaction,
            embed=ui.success(
                "🌐 Application submitted!",
                f"Application ID: `{app}`\n"
                "The Global Creator will review it."),
            view=BackView())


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
        await safe_edit_message(
            interaction, embed=marketplace_embed(),
            view=MarketplaceView())

    @discord.ui.button(label="My Profile", emoji="👤", row=0)
    async def profile(self, interaction, button):
        await self._section(
            interaction, "👤 My Profile",
            "Your gaming identity card.",
            [("Profile Card", "🐱", profile_card),
             ("Inventory", "🎒", inventory_view),
             ("Achievements", "🏅", achievements_view),
             ("Customise", "🎨", lambda i: i.response.send_modal(CustomiseModal()))])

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
            [("Daily Reward", "🎁", daily_claim),
             ("Transfer", "💸", lambda i: i.response.send_modal(TransferModal())),
             ("History", "🧾", coin_history)])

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

    @discord.ui.button(label="Middleman", emoji="🤝", row=1)
    async def middleman(self, interaction, button):
        await safe_edit_message(
            interaction,
            embed=ui.embed(
                "🤝 Middleman",
                "Request a verified middleman for a deal, apply "
                "to become one, or manage your deal. KAT never "
                "holds or transfers real money."),
            view=MiddlemanView())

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
            [("Preferences", "🔔", notif_prefs),
             ("History", "📬", notif_history)])

    @discord.ui.button(label="KAT Network", emoji="🌐", row=2)
    async def network(self, interaction, button):
        await self._section(
            interaction, "🌐 KAT Network",
            "Listings across connected servers.",
            [("Browse", "🌐", network_browse),
             ("Search", "🔎", lambda i: i.response.send_modal(NetworkSearchModal())),
             ("My Inquiries", "📨", my_inquiries)])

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
            [("Daily Quests", "🎯", quests_view),
             ("Achievements", "🏆", achievements_view),
             ("Leaderboards", "📊", leaderboards_view)])

    @discord.ui.button(label="Help", emoji="📚", row=2)
    async def help_section(self, interaction, button):
        await self._section(
            interaction, "📚 Help",
            "Open → Select → Fill → Preview → Confirm → Done.",
            [("Guide", "📖", guide_view),
             ("Ask KAT AI", "🤖", lambda i: i.response.send_modal(AskAiModal())),
             ("Ask Server Rules", "📚", lambda i: i.response.send_modal(AskRulesModal())),
             ("Find a Record", "🔍", lambda i: i.response.send_modal(FindModal())),
             ("Apply for Server", "🌐", lambda i: i.response.send_modal(ApplyModal()))])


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


class MiddlemanView(BackView):
    """Member middleman entry points (V47). Staff actions live
    under /staff middleman-*; fees/deposits stay gated."""

    def _cog(self, interaction):
        return interaction.client.get_cog("Middleman")

    @discord.ui.button(label="Request a Middleman", emoji="🤝",
                       style=discord.ButtonStyle.success)
    async def request(self, interaction, button):
        from kat_market.cogs.middleman import RequestDealModal
        await interaction.response.send_modal(
            RequestDealModal(self._cog(interaction)))

    @discord.ui.button(label="Apply to be Middleman", emoji="📝")
    async def apply(self, interaction, button):
        from kat_market.cogs.middleman import ApplyModal
        await interaction.response.send_modal(ApplyModal())

    @discord.ui.button(label="Go Available", emoji="🟢")
    async def available(self, interaction, button):
        await self._set_availability(interaction, True)

    @discord.ui.button(label="Go Unavailable", emoji="⚪")
    async def unavailable(self, interaction, button):
        await self._set_availability(interaction, False)

    async def _set_availability(self, interaction, available):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        from kat_market.services.middleman import set_availability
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

    @discord.ui.button(label="Confirm Deal", emoji="✅")
    async def confirm(self, interaction, button):
        from kat_market.cogs.middleman import DealActionModal
        await interaction.response.send_modal(
            DealActionModal("confirm", self._cog(interaction)))

    @discord.ui.button(label="Dispute Deal", emoji="⚠️")
    async def dispute(self, interaction, button):
        from kat_market.cogs.middleman import DealActionModal
        await interaction.response.send_modal(
            DealActionModal("dispute", self._cog(interaction)))

    @discord.ui.button(label="Cancel Deal", emoji="❌")
    async def cancel(self, interaction, button):
        from kat_market.cogs.middleman import DealActionModal
        await interaction.response.send_modal(
            DealActionModal("cancel", self._cog(interaction)))


class ReportCategoryView(BackView):
    """Pick a scam category, then the report form opens."""

    def __init__(self):
        super().__init__()
        from kat_market.services.security import SCAM_CATEGORIES
        select = discord.ui.Select(
            placeholder="What kind of scam?",
            options=[discord.SelectOption(label=c, value=c)
                     for c in SCAM_CATEGORIES])
        select.callback = self._selected
        self.add_item(select)

    async def _selected(self, interaction):
        from kat_market.cogs.security import ReportFormModal
        await interaction.response.send_modal(
            ReportFormModal(interaction.data["values"][0]))


class SecurityAlertsView(BackView):
    @discord.ui.button(label="Report a Scam", emoji="📝",
                       style=discord.ButtonStyle.danger)
    async def report(self, interaction, button):
        await safe_edit_message(
            interaction,
            embed=ui.embed(
                "🛡️ Report a Scam",
                "Pick a category. Your report and evidence stay "
                "private to staff — a report alone does not "
                "prove guilt."),
            view=ReportCategoryView())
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
