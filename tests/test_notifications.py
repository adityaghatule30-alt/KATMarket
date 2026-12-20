"""V19 notification + giveaway tests."""

import os
import unittest
import uuid

import asyncpg

from kat_market.services import giveaways, notifications

TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")
G = 950001
USER = int(uuid.uuid4().int % 10**12) + 1000


@unittest.skipUnless(TEST_DATABASE_URL, "KAT_TEST_DATABASE_URL not set")
class NotificationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = await asyncpg.create_pool(
            TEST_DATABASE_URL, min_size=1, max_size=4)

    async def asyncTearDown(self):
        await self.pool.close()

    async def test_notify_idempotent_and_claim(self):
        key = f"t:{uuid.uuid4().hex}"
        event = await notifications.notify(
            self.pool, guild_id=G, recipient_discord_id=USER,
            category="MARKETPLACE", title="New inquiry",
            body="Someone is interested.", idempotency_key=key)
        self.assertIsNotNone(event)
        duplicate = await notifications.notify(
            self.pool, guild_id=G, recipient_discord_id=USER,
            category="MARKETPLACE", title="New inquiry",
            body="Someone is interested.", idempotency_key=key)
        self.assertIsNone(duplicate)
        deliveries = await notifications.claim_deliveries(self.pool)
        mine = [d for d in deliveries
                if d["event"]["id"] == event["id"]]
        self.assertEqual(len(mine), 1)
        status = await notifications.mark_delivery(
            self.pool, delivery_id=mine[0]["id"], success=True)
        self.assertEqual(status, "SENT")

    async def test_disabled_preference_suppressed(self):
        user = USER + 7
        await notifications.set_preference(
            self.pool, guild_id=G, user_discord_id=user,
            category="EVENTS", discord_dm=False)
        event = await notifications.notify(
            self.pool, guild_id=G, recipient_discord_id=user,
            category="EVENTS", title="Event soon", body="Soon",
            idempotency_key=f"t:{uuid.uuid4().hex}")
        async with self.pool.acquire() as conn:
            status = await conn.fetchval(
                "SELECT status FROM notification_deliveries "
                "WHERE event_id=$1", event["id"])
        self.assertEqual(status, "SUPPRESSED")
        # History still preserved.
        rows = await notifications.history(
            self.pool, user_discord_id=user)
        self.assertTrue(rows)

    async def test_permanent_failure_no_retry(self):
        event = await notifications.notify(
            self.pool, guild_id=G, recipient_discord_id=USER + 9,
            category="SHOP", title="Receipt", body="Done",
            idempotency_key=f"t:{uuid.uuid4().hex}")
        deliveries = await notifications.claim_deliveries(self.pool)
        mine = [d for d in deliveries
                if d["event"]["id"] == event["id"]][0]
        status = await notifications.mark_delivery(
            self.pool, delivery_id=mine["id"], success=False,
            error="DMs disabled", permanent=True)
        self.assertEqual(status, "FAILED")

    async def test_giveaway_winner_once_and_claim(self):
        giveaway = await giveaways.create(
            self.pool, guild_id=G, title="Test Giveaway",
            prize="500 KAT Coins", prize_coins=500)
        await giveaways.enter(
            self.pool, giveaway_id=giveaway["id"],
            user_discord_id=USER)
        await giveaways.enter(  # duplicate entry, no duplicate DM
            self.pool, giveaway_id=giveaway["id"],
            user_discord_id=USER)
        result = await giveaways.end(
            self.pool, giveaway_id=giveaway["id"])
        self.assertEqual(int(result["winner"]), USER)
        with self.assertRaises(ValueError):
            await giveaways.end(
                self.pool, giveaway_id=giveaway["id"])
        async with self.pool.acquire() as conn:
            winner_dms = await conn.fetchval(
                "SELECT COUNT(*) FROM notification_events WHERE "
                "idempotency_key=$1",
                f"giveaway-winner:{giveaway['id']}")
        self.assertEqual(winner_dms, 1)
        await giveaways.claim(
            self.pool, giveaway_id=giveaway["id"],
            user_discord_id=USER)
        with self.assertRaises(ValueError):
            await giveaways.claim(
                self.pool, giveaway_id=giveaway["id"],
                user_discord_id=USER)


if __name__ == "__main__":
    unittest.main()
