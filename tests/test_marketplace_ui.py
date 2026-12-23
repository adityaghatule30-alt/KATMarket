"""V58 marketplace layout."""
import discord
from kat_market.cogs.dashboard import (
    MarketplaceView, MarketplaceBackView, CategorySelect,
    marketplace_embed)


def test_marketplace_layout():
    view = MarketplaceView()
    selects = [c for c in view.children
               if isinstance(c, discord.ui.Select)]
    buttons = [c for c in view.children
               if isinstance(c, discord.ui.Button)]
    assert len(selects) == 1
    assert selects[0].placeholder == \
        "Choose a marketplace category"
    assert [o.label for o in selects[0].options] == [
        "Cars", "Skins", "Houses", "Businesses",
        "Other Items"]
    assert [(b.label, b.row) for b in buttons] == [
        ("Sell an Item", 1), ("Search", 1),
        ("Wishlist", 2), ("My Listings", 2), ("Home", 3)]
    assert all(b.callback for b in buttons)


def test_embed_and_back_view():
    embed = marketplace_embed()
    assert embed.title == "🛒 Marketplace"
    assert "Browse vehicles" in embed.description
    assert embed.footer.text == \
        "🐈 KAT Market • Premium Gaming Marketplace"
    labels = [c.label for c in MarketplaceBackView(
        show_catalogue=True).children]
    assert set(labels) == {"Vehicle Catalogue", "Back", "Home"}
