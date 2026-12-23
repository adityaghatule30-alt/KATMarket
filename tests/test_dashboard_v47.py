"""V47: five-command mode must not orphan built flows.

/middleman, /security, /catalogue-dashboard and /ask are
removed from the tree, so /kat (member) and /staff (staff)
must reach the same services.
"""
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from kat_market.cogs.dashboard import (
    MainView, MiddlemanView, ReportCategoryView,
    SecurityAlertsView)
from kat_market.cogs.general import General
from kat_market.cogs.middleman import (
    RequestDealModal, parse_user_id)
from kat_market.cogs.partner_staff import PartnerStaff
from kat_market.cogs.security import ReportFormModal
from kat_market.services.security import SCAM_CATEGORIES


def _interaction():
    interaction = MagicMock()
    interaction.guild_id = 111
    interaction.user.id = 222
    interaction.response.is_done.return_value = True
    interaction.followup.send = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.response.send_modal = AsyncMock()
    return interaction


class DashboardV47Tests(unittest.IsolatedAsyncioTestCase):
    def test_main_view_has_middleman_button(self):
        labels = [c.label for c in MainView().children]
        self.assertIn("Middleman", labels)

    async def test_marketplace_and_help_sections(self):
        view = MainView()
        captured = {}

        async def capture(interaction, title, description,
                          buttons):
            captured[title] = [label for label, _e, _h in buttons]

        view._section = capture
        await view.help_section.callback(MagicMock())
        from kat_market.cogs.dashboard import (
            MarketplaceBackView, MarketplaceView)
        labels = [c.label for c in MarketplaceView().children
                  if hasattr(c, "label")]
        self.assertIn("Sell an Item", labels)
        # Catalogue reachable via Cars category page (V58)
        back_labels = [c.label for c in MarketplaceBackView(
            show_catalogue=True).children]
        self.assertIn("Vehicle Catalogue", back_labels)
        self.assertIn("Ask KAT AI", captured["📚 Help"])

    def test_middleman_view_buttons(self):
        labels = [c.label for c in MiddlemanView().children]
        for expected in ("Request a Middleman",
                         "Apply to be Middleman", "Go Available",
                         "Go Unavailable", "Confirm Deal",
                         "Dispute Deal", "Cancel Deal"):
            self.assertIn(expected, labels)

    def test_security_report_entry(self):
        labels = [c.label for c in SecurityAlertsView().children]
        self.assertIn("Report a Scam", labels)
        view = ReportCategoryView()
        selects = [c for c in view.children
                   if hasattr(c, "options")]
        self.assertEqual(
            [o.value for o in selects[0].options],
            SCAM_CATEGORIES)

    def test_admin_group_after_cleanup(self):
        # V53: staff system removed; only admin commands remain.
        names = [c.name for c in PartnerStaff.staff.commands]
        self.assertEqual(
            sorted(names),
            ["approve-application", "leave-all-servers",
             "redeem", "reset-applications", "revoke"])

    def test_parse_user_id(self):
        self.assertEqual(parse_user_id("<@123>"), 123)
        self.assertEqual(parse_user_id("<@!456>"), 456)
        self.assertEqual(parse_user_id("789"), 789)
        with self.assertRaises(ValueError):
            parse_user_id("not-a-user")

    async def test_request_deal_modal_uses_existing_service(self):
        modal = RequestDealModal(cog=None)
        modal.seller._value = "<@999>"
        modal.amount._value = "1,000"
        modal.listing_id._value = ""
        interaction = _interaction()
        with patch("kat_market.cogs.middleman.get_pool",
                   return_value=MagicMock()), patch(
                "kat_market.cogs.middleman.request_deal",
                new=AsyncMock(return_value={"id": 7})) as req, \
                patch("kat_market.cogs.middleman.offer_deal",
                      new=AsyncMock(return_value=None)):
            await modal.on_submit(interaction)
        req.assert_awaited_once()
        kwargs = req.await_args.kwargs
        self.assertEqual(kwargs["seller_discord_id"], 999)
        self.assertEqual(kwargs["amount"], 1000)
        self.assertIsNone(kwargs["listing_id"])
        sent = interaction.followup.send.await_args.args[0]
        self.assertIn("Deal #7", sent)
        self.assertIn("/staff middleman-offer", sent)

    async def test_report_form_modal_fields(self):
        modal = ReportFormModal("Fake listing")
        modal.description._value = "Paid and never delivered."
        modal.accused._value = "<@555>"
        modal.ingame_name._value = "ScammerX"
        modal.ingame_id._value = ""
        interaction = _interaction()
        with patch(
                "kat_market.cogs.security."
                "_submit_report_with_evidence",
                new=AsyncMock()) as submit:
            await modal.on_submit(interaction)
        fields = submit.await_args.args[1]
        self.assertEqual(fields["category"], "Fake listing")
        self.assertEqual(fields["accused_discord_id"], 555)
        self.assertEqual(fields["ingame_name"], "ScammerX")
        self.assertIsNone(fields["ingame_id"])

    async def test_guide_points_at_kat_not_removed_commands(self):
        cog = General(MagicMock())
        interaction = _interaction()
        await cog.guide.callback(cog, interaction)
        text = interaction.response.send_message.await_args.args[0]
        self.assertIn("/kat", text)
        self.assertNotIn("/market", text)
        self.assertNotIn("/community", text)


if __name__ == "__main__":
    unittest.main()
