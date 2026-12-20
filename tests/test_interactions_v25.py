"""V25 interaction reliability regression tests.

Mocked Discord interactions exercising actual callbacks: defer-first
ordering, modal-opening (no defer), already-acknowledged handling,
expired interactions (10062), central error mapping, HomeView
ownership, and concurrent daily claims (PostgreSQL, skipped without
KAT_TEST_DATABASE_URL).
"""

import asyncio
import itertools
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
from discord import app_commands

from kat_market.utils import interactions as ix

_ids = itertools.count(10_000_000)


def make_interaction(user_id=111, guild_id=222):
    interaction = SimpleNamespace()
    interaction.id = next(_ids)
    interaction.guild_id = guild_id
    interaction.guild = SimpleNamespace(
        id=guild_id, name="Test", owner_id=999, me=None)
    interaction.user = SimpleNamespace(
        id=user_id, display_name="Tester",
        display_avatar=SimpleNamespace(url="https://x/y.png"),
        guild_permissions=SimpleNamespace(administrator=True),
        roles=[], bot=False)
    interaction.command = None
    interaction.created_at = None
    interaction.client = MagicMock()
    state = {"done": False}
    response = MagicMock()
    response.is_done = lambda: state["done"]

    async def defer(**kwargs):
        state["done"] = True
        interaction.defer_kwargs = kwargs

    async def send_message(*args, **kwargs):
        state["done"] = True

    async def edit_message(*args, **kwargs):
        state["done"] = True

    response.defer = AsyncMock(side_effect=defer)
    response.send_message = AsyncMock(side_effect=send_message)
    response.edit_message = AsyncMock(side_effect=edit_message)
    response.send_modal = AsyncMock(
        side_effect=lambda *a, **k: state.update(done=True))
    interaction.response = response
    interaction.followup = SimpleNamespace(send=AsyncMock())
    interaction.edit_original_response = AsyncMock()
    interaction._state = state
    return interaction


def not_found_10062():
    resp = MagicMock()
    resp.status = 404
    resp.reason = "Not Found"
    return discord.NotFound(
        resp, {"code": 10062, "message": "Unknown interaction"})


class HelperTests(unittest.IsolatedAsyncioTestCase):
    async def test_safe_defer_noops_when_already_acknowledged(self):
        interaction = make_interaction()
        interaction._state["done"] = True
        self.assertFalse(await ix.safe_defer(interaction))
        interaction.response.defer.assert_not_called()

    async def test_safe_respond_auto_edits_after_defer(self):
        interaction = make_interaction()
        await ix.safe_defer(interaction, ephemeral=True)
        await ix.safe_respond(interaction, "hi", ephemeral=True)
        interaction.edit_original_response.assert_awaited_once()
        interaction.response.send_message.assert_not_called()

    async def test_safe_respond_followup_mode(self):
        interaction = make_interaction()
        await ix.safe_defer(interaction, ephemeral=True)
        await ix.safe_respond(
            interaction, "hi", mode="followup", ephemeral=True)
        interaction.followup.send.assert_awaited_once()
        interaction.edit_original_response.assert_not_called()

    async def test_expired_interaction_never_retried(self):
        interaction = make_interaction()
        interaction.response.defer = AsyncMock(
            side_effect=not_found_10062())
        self.assertFalse(await ix.safe_defer(interaction))
        # Dead token remembered: no further API attempts.
        await ix.safe_edit_original(interaction, "x")
        await ix.safe_followup(interaction, "x")
        interaction.edit_original_response.assert_not_called()
        interaction.followup.send.assert_not_called()

    async def test_duplicate_ack_prevented(self):
        interaction = make_interaction()
        interaction.response.defer = AsyncMock(
            side_effect=discord.InteractionResponded(MagicMock()))
        self.assertFalse(await ix.safe_defer(interaction))

    async def test_safe_error_exactly_once(self):
        interaction = make_interaction()
        self.assertTrue(await ix.safe_error(interaction, "boom"))
        self.assertFalse(await ix.safe_error(interaction, "again"))
        interaction.response.send_message.assert_awaited_once()

    async def test_plain_defer_error_uses_followup(self):
        interaction = make_interaction()
        await ix.safe_defer(interaction, thinking=False)
        await ix.safe_error(interaction, "denied")
        interaction.followup.send.assert_awaited_once()
        interaction.edit_original_response.assert_not_called()


class CentralErrorTests(unittest.IsolatedAsyncioTestCase):
    async def test_10062_no_user_message_attempt(self):
        interaction = make_interaction()
        category = await ix.handle_interaction_error(
            interaction,
            app_commands.CommandInvokeError(
                MagicMock(), not_found_10062()),
            name="daily")
        self.assertEqual(category, "expired_10062")
        interaction.response.send_message.assert_not_called()
        interaction.followup.send.assert_not_called()

    async def test_cooldown_friendly_message(self):
        interaction = make_interaction()
        error = app_commands.CommandOnCooldown(
            SimpleNamespace(per=60), 12)
        category = await ix.handle_interaction_error(
            interaction, error, name="daily")
        self.assertEqual(category, "cooldown")
        interaction.response.send_message.assert_awaited_once()

    async def test_check_failure_and_unexpected(self):
        interaction = make_interaction()
        category = await ix.handle_interaction_error(
            interaction, app_commands.CheckFailure("no"), name="x")
        self.assertEqual(category, "check_failure")
        interaction2 = make_interaction()
        category = await ix.handle_interaction_error(
            interaction2, RuntimeError("db down"), name="y")
        self.assertEqual(category, "unexpected")
        interaction2.response.send_message.assert_awaited_once()

    async def test_forbidden(self):
        interaction = make_interaction()
        resp = MagicMock()
        resp.status = 403
        resp.reason = "Forbidden"
        error = discord.Forbidden(
            resp, {"code": 50013, "message": "Missing Permissions"})
        category = await ix.handle_interaction_error(
            interaction, error, name="z")
        self.assertEqual(category, "forbidden")
        interaction.response.send_message.assert_awaited_once()


class CallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_home_defers_before_slow_queries(self):
        from kat_market.cogs import experience as exp_cog
        order = []
        interaction = make_interaction()
        orig_defer = interaction.response.defer

        async def defer(**kwargs):
            order.append("defer")
            await orig_defer(**kwargs)
        interaction.response.defer = AsyncMock(side_effect=defer)

        async def slow_wallet(*a, **k):
            order.append("wallet")
            await asyncio.sleep(0)
            return {"balance": 500, "xp": 120, "daily_streak": 3}

        async def slow_profile(*a, **k):
            order.append("profile")
            return {"stats": {"active_listings": 2}}

        cog = exp_cog.Experience(MagicMock())
        with patch.object(exp_cog, "get_pool", return_value=object()), \
                patch.object(exp_cog, "get_wallet", slow_wallet), \
                patch.object(exp_cog.profile_service, "profile_data",
                             slow_profile):
            await exp_cog.Experience.home.callback(cog, interaction)
        self.assertEqual(order[0], "defer")
        self.assertEqual(
            interaction.defer_kwargs,
            {"ephemeral": True, "thinking": True})
        interaction.edit_original_response.assert_awaited_once()
        kwargs = interaction.edit_original_response.await_args.kwargs
        self.assertIsInstance(kwargs["view"], exp_cog.HomeView)
        self.assertEqual(kwargs["view"].owner_id, interaction.user.id)
        interaction.response.send_message.assert_not_called()

    async def test_daily_success_and_already_claimed(self):
        from kat_market.cogs import experience as exp_cog
        cog = exp_cog.Experience(MagicMock())
        interaction = make_interaction()
        with patch.object(exp_cog, "get_pool", return_value=object()), \
                patch.object(exp_cog, "claim_daily", AsyncMock(
                    return_value={"amount": 110, "streak": 2})), \
                patch.object(exp_cog.xp_service, "award_xp",
                             AsyncMock()):
            await exp_cog.Experience.daily.callback(cog, interaction)
        interaction.response.defer.assert_awaited_once()
        interaction.edit_original_response.assert_awaited_once()

        interaction2 = make_interaction()
        with patch.object(exp_cog, "get_pool", return_value=object()), \
                patch.object(exp_cog, "claim_daily", AsyncMock(
                    side_effect=ValueError("already claimed"))):
            await exp_cog.Experience.daily.callback(cog, interaction2)
        interaction2.response.defer.assert_awaited_once()
        interaction2.edit_original_response.assert_awaited_once()
        interaction2.response.send_message.assert_not_called()

    async def test_home_view_ownership(self):
        from kat_market.cogs.experience import HomeView
        view = HomeView(owner_id=111)
        owner = make_interaction(user_id=111)
        other = make_interaction(user_id=222)
        self.assertTrue(await view.interaction_check(owner))
        self.assertFalse(await view.interaction_check(other))
        other.response.send_message.assert_awaited_once()

    async def test_buy_button_plain_defer_then_edit(self):
        from kat_market.cogs import shop_ui
        order = []
        interaction = make_interaction(user_id=111)
        orig = interaction.response.defer

        async def defer(**kwargs):
            order.append(("defer", kwargs))
            await orig(**kwargs)
        interaction.response.defer = AsyncMock(side_effect=defer)

        async def buy(*a, **k):
            order.append(("buy", None))
            return {"item": {"name": "Badge", "price_coins": 50},
                    "transaction_id": 7, "balance_after": 450}

        view = shop_ui.BuyConfirmView(
            {"product_key": "badge"}, 222, 111)
        with patch.object(shop_ui, "get_pool", return_value=object()), \
                patch.object(shop_ui.shop_service, "buy", buy):
            await view.confirm.callback(interaction)
        self.assertEqual(order[0][0], "defer")
        self.assertEqual(order[0][1]["thinking"], False)
        self.assertEqual(order[1][0], "buy")
        interaction.edit_original_response.assert_awaited_once()

        # Another member cannot confirm someone else's purchase.
        stranger = make_interaction(user_id=999)
        with patch.object(shop_ui.shop_service, "buy",
                          AsyncMock()) as buy_mock:
            await view.confirm.callback(stranger)
        buy_mock.assert_not_called()
        stranger.followup.send.assert_awaited_once()

    async def test_select_callback_defers_first(self):
        from kat_market.cogs import multi_server as ms_cog
        interaction = make_interaction()
        select = ms_cog.FeatureSelect({"MARKETPLACE": True})
        select._values = ["MARKETPLACE"]
        with patch.object(ms_cog, "_is_admin", return_value=True), \
                patch.object(ms_cog, "get_pool", return_value=object()), \
                patch.object(ms_cog.ms, "set_feature",
                             AsyncMock()) as set_feature:
            await select.callback(interaction)
        interaction.response.defer.assert_awaited_once()
        set_feature.assert_awaited_once()
        interaction.edit_original_response.assert_awaited_once()

    async def test_modal_submit_defers_first(self):
        from kat_market.cogs import multi_server as ms_cog
        interaction = make_interaction()
        modal = ms_cog.InfoModal()
        with patch.object(ms_cog, "_is_admin", return_value=True), \
                patch.object(ms_cog, "get_pool", return_value=object()), \
                patch.object(ms_cog.ms, "update_settings",
                             AsyncMock()) as update:
            await modal.on_submit(interaction)
        interaction.response.defer.assert_awaited_once()
        update.assert_awaited_once()
        interaction.edit_original_response.assert_awaited_once()

    async def test_modal_opening_does_not_defer(self):
        from kat_market.cogs import multi_server as ms_cog
        interaction = make_interaction()
        view = ms_cog.SetupView()
        with patch.object(ms_cog, "_is_admin", return_value=True):
            await view.info.callback(interaction)
        interaction.response.send_modal.assert_awaited_once()
        interaction.response.defer.assert_not_called()

    async def test_view_on_error_sends_one_friendly(self):
        view = ix.KATView(timeout=60)
        interaction = make_interaction()
        await view.on_error(
            interaction, RuntimeError("boom"), MagicMock())
        interaction.response.send_message.assert_awaited_once()


TEST_DATABASE_URL = os.environ.get("KAT_TEST_DATABASE_URL")


@unittest.skipUnless(TEST_DATABASE_URL, "KAT_TEST_DATABASE_URL not set")
class ConcurrentDailyDbTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_daily_claims_grant_once(self):
        import uuid

        import asyncpg

        from kat_market.services.economy import claim_daily
        pool = await asyncpg.create_pool(
            TEST_DATABASE_URL, min_size=1, max_size=4)
        try:
            user = int(uuid.uuid4().int % 10**12) + 1000
            results = await asyncio.gather(
                claim_daily(pool, guild_id=940099,
                            user_discord_id=user),
                claim_daily(pool, guild_id=940099,
                            user_discord_id=user),
                return_exceptions=True)
            successes = [r for r in results
                         if isinstance(r, dict)]
            failures = [r for r in results
                        if isinstance(r, ValueError)]
            self.assertEqual(len(successes), 1)
            self.assertEqual(len(failures), 1)
        finally:
            await pool.close()


if __name__ == "__main__":
    unittest.main()
