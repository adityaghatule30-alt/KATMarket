"""V46: /kat Marketplace must offer selling, not only browsing.

Five-command mode removes /market, so the dashboard is the only
member entry point. Sell reuses the existing MarketView panels.
"""
import unittest
from unittest.mock import AsyncMock, MagicMock

from kat_market.cogs.dashboard import MainView, sell_menu
from kat_market.cogs.marketplace import MarketView


class DashboardSellTests(unittest.IsolatedAsyncioTestCase):
    async def test_sell_menu_opens_existing_market_panel(self):
        interaction = MagicMock()
        interaction.response.send_message = AsyncMock()
        await sell_menu(interaction)
        interaction.response.send_message.assert_awaited_once()
        kwargs = interaction.response.send_message.await_args.kwargs
        self.assertTrue(kwargs["ephemeral"])
        self.assertIsInstance(kwargs["view"], MarketView)
        labels = [item.label for item in kwargs["view"].children]
        for expected in ("Cars", "Skins", "Houses & Apartments",
                         "Businesses", "Other Items"):
            self.assertIn(expected, labels)

    async def test_marketplace_section_includes_sell_button(self):
        view = MainView()
        captured = {}

        async def capture(interaction, title, description, buttons):
            captured["buttons"] = buttons

        view._section = capture
        await view.marketplace.callback(MagicMock())
        labels = [label for label, _emoji, _handler
                  in captured["buttons"]]
        self.assertIn("Sell an Item", labels)


if __name__ == "__main__":
    unittest.main()
