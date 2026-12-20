"""Milestone A reliability tests.

Cross-server evidence isolation, created_by preservation, submission
limits, durable Discord action retry (failed edits/DMs), concurrent
decisions, duplicate submissions and idempotent recovery. Fake
asyncpg pool + mocked Discord; live systems are not proven here.
"""

import asyncio
import unittest
from unittest.mock import AsyncMock, Mock

from kat_market.cogs.vehicle_review import build_public_embed
from kat_market.services.discord_actions import (
    ACTION_SELLER_DM,
    enqueue_action,
    list_listing_actions,
)
from kat_market.services.staff_permissions import (
    configure_vehicle_review_role,
)
from kat_market.services.vehicle_reviews import (
    check_submission_limits,
    decide_listing,
    get_listing_images,
)

from tests.test_vehicle_review import (
    GUILD_ID,
    SELLER_ID,
    STAFF_ID,
    ApprovalTestCase as _ApprovalTestCase,
    forbidden_error,
    http_error,
)

_ApprovalTestCase.__test__ = False


class MilestoneATests(_ApprovalTestCase):
    async def test_cross_server_evidence_access_denied(self):
        images = await get_listing_images(
            self.pool, listing_id=7, guild_id=999999
        )
        self.assertEqual(images, [])
        same_server = await get_listing_images(
            self.pool, listing_id=7, guild_id=GUILD_ID
        )
        self.assertEqual(len(same_server), 2)

        interaction = self.make_interaction()
        interaction.guild_id = 999999
        await self.cog.send_evidence(interaction, 7)
        sent = interaction.followup.send.await_args
        self.assertIn("not found in this server", sent.args[0])
        self.assertNotIn("files", sent.kwargs)

    async def test_created_by_preserved_on_role_reconfigure(self):
        await configure_vehicle_review_role(
            self.pool,
            guild_id=GUILD_ID,
            role_id=701,
            actor_discord_id=12345,
            display_name="New Staff Role",
        )
        config = self.pool.role_configs[("100", "VEHICLE_REVIEWER")]
        self.assertEqual(config["created_by_discord_id"], "888")
        self.assertEqual(config["configured_by_discord_id"], "12345")
        self.assertEqual(config["discord_role_id"], "701")

    async def test_submission_limits_pending_cooldown_duplicate(self):
        # Duplicate of the seeded pending BMW at same price.
        reason = await check_submission_limits(
            self.pool, guild_id=GUILD_ID, seller_discord_id=SELLER_ID,
            car_name="bmw 987", asking_price=6_500_000,
        )
        self.assertIn("already have an active listing", reason)

        # Pending cap.
        self.pool.add_listing(id=8, car_name="Audi", asking_price=1)
        self.pool.add_listing(id=9, car_name="Kia", asking_price=2)
        reason = await check_submission_limits(
            self.pool, guild_id=GUILD_ID, seller_discord_id=SELLER_ID,
            car_name="Other", asking_price=3,
        )
        self.assertIn("waiting for staff review", reason)

        # Cooldown for a different seller with a recent submission.
        self.pool.add_listing(
            id=10, seller_discord_id="201", car_name="Ford",
            asking_price=4, status="REJECTED", recent_submission=True,
        )
        reason = await check_submission_limits(
            self.pool, guild_id=GUILD_ID, seller_discord_id=201,
            car_name="Other", asking_price=3,
        )
        self.assertIn("wait a minute", reason)

        # Clean seller passes.
        reason = await check_submission_limits(
            self.pool, guild_id=GUILD_ID, seller_discord_id=202,
            car_name="Other", asking_price=3,
        )
        self.assertIsNone(reason)

    async def test_concurrent_approve_reject_single_decision(self):
        outcomes = await asyncio.gather(
            decide_listing(
                self.pool, listing_id=7, guild_id=GUILD_ID,
                reviewer_discord_id=STAFF_ID, decision="APPROVED",
            ),
            decide_listing(
                self.pool, listing_id=7, guild_id=GUILD_ID,
                reviewer_discord_id=STAFF_ID, decision="REJECTED",
                reason="bad evidence",
            ),
        )
        decided = [o for o in outcomes if o.decided_now]
        self.assertEqual(len(decided), 1)
        self.assertEqual(len(self.pool.reviews), 1)

    async def test_failed_dm_retried_without_second_decision(self):
        self.seller.send = AsyncMock(side_effect=forbidden_error())
        interaction = self.make_interaction()
        message = await self.cog.handle_decision(
            interaction, 7, "APPROVED"
        )
        self.assertIn("queued for retry", message)
        actions = await list_listing_actions(
            self.pool, listing_id=7, guild_id=GUILD_ID
        )
        dm = [a for a in actions if a["action_type"] == ACTION_SELLER_DM]
        self.assertEqual(dm[0]["status"], "FAILED")
        self.assertEqual(len(self.pool.reviews), 1)

        # Seller opens DMs; reconciliation retries only the DM.
        self.seller.send = AsyncMock()
        listing = self.pool.listings[7]
        await self.cog._enqueue_listing_actions(
            listing, include_dm=True
        )
        results = await self.cog.process_action_queue(listing_id=7)
        self.assertTrue(results[ACTION_SELLER_DM])
        self.seller.send.assert_awaited_once()
        self.assertEqual(len(self.pool.reviews), 1)

        # A delivered DM is never queued/sent again.
        await self.cog._enqueue_listing_actions(
            listing, include_dm=True
        )
        results = await self.cog.process_action_queue(listing_id=7)
        self.assertNotIn(ACTION_SELLER_DM, results)
        self.seller.send.assert_awaited_once()

    async def test_failed_public_edit_queued_then_recovers(self):
        self.public_message.edit = AsyncMock(side_effect=http_error())
        interaction = self.make_interaction()
        message = await self.cog.handle_decision(
            interaction, 7, "APPROVED"
        )
        self.assertIn("queued for retry", message)
        self.assertEqual(self.pool.listings[7]["status"], "APPROVED")

        self.public_message.edit = AsyncMock()
        await self.cog._enqueue_listing_actions(
            self.pool.listings[7], include_dm=False
        )
        results = await self.cog.process_action_queue(listing_id=7)
        self.assertTrue(results["PUBLIC_UPDATE"])
        self.public_message.edit.assert_awaited()

    async def test_repost_review_copy_idempotent(self):
        listing = self.pool.listings[7]
        ok = await self.cog._repost_review_message(listing)
        self.assertTrue(ok)
        # Existing copy edited in place; no duplicate post.
        self.review_message.edit.assert_awaited()
        self.review_channel.send.assert_not_awaited()

    async def test_public_embed_never_exposes_licence(self):
        embed = build_public_embed(self.pool.listings[7], "car.png")
        text = str(embed.to_dict())
        self.assertNotIn("licence", text.lower())
        self.assertNotIn("kat-market-media", text)
        self.assertNotIn("vehicles/100", text)

    async def test_queue_enqueue_dedupe_done_is_noop(self):
        row = await enqueue_action(
            self.pool, guild_id=GUILD_ID, listing_id=7,
            action_type=ACTION_SELLER_DM,
            dedupe_key="vehicle:7:dm:APPROVED",
            payload={"decision": "APPROVED"},
        )
        self.pool.action_queue["vehicle:7:dm:APPROVED"]["status"] = "DONE"
        again = await enqueue_action(
            self.pool, guild_id=GUILD_ID, listing_id=7,
            action_type=ACTION_SELLER_DM,
            dedupe_key="vehicle:7:dm:APPROVED",
            payload={"decision": "APPROVED"},
        )
        self.assertEqual(row["id"], again["id"])
        self.assertEqual(again["status"], "DONE")
        self.assertEqual(len(self.pool.action_queue), 1)


MilestoneATests.__test__ = True


if __name__ == "__main__":
    unittest.main()
