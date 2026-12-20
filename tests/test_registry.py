"""V26 central registry tests."""

import os
import unittest
import uuid

import asyncpg

from kat_market.services import registry

TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")


class IdTests(unittest.TestCase):
    def test_public_ids(self):
        self.assertEqual(
            registry.public_id("VEHICLE", 145), "KAT-VEH-000145")
        self.assertEqual(
            registry.public_id("DEAL", 184), "KAT-DEAL-000184")
        self.assertEqual(
            registry.parse_public_id("kat-ticket-000071"),
            ("TICKET", 71))
        self.assertIsNone(registry.parse_public_id("hello"))


@unittest.skipUnless(TEST_DATABASE_URL, "KAT_TEST_DATABASE_URL not set")
class RegistryDbTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = await asyncpg.create_pool(
            TEST_DATABASE_URL, min_size=1, max_size=4)
        self.sale_id = int(uuid.uuid4().int % 10**9) + 1000

    async def asyncTearDown(self):
        await self.pool.close()

    async def test_deal_registry_idempotent_and_privacy(self):
        deal = await registry.register_verified_deal(
            self.pool, sale_record_id=self.sale_id,
            listing_public_id="KAT-VEH-000145", category="CAR",
            item_name="BMW M5", seller_discord_id=111,
            buyer_discord_id=222, origin_guild_id=960002,
            final_price=15000000)
        again = await registry.register_verified_deal(
            self.pool, sale_record_id=self.sale_id,
            item_name="BMW M5", final_price=15000000)
        self.assertEqual(deal["deal_id"], again["deal_id"])
        async with self.pool.acquire() as conn:
            count = await conn.fetchval(
                "SELECT COUNT(*) FROM deal_registry "
                "WHERE sale_record_id=$1", self.sale_id)
        self.assertEqual(count, 1)
        # Public view hides identities; participant sees them.
        public = await registry.find(
            self.pool, public_id_value=deal["deal_id"],
            requester_discord_id=999)
        self.assertIsNone(public["seller_discord_id"])
        self.assertEqual(public["final_price"], 15000000)
        participant = await registry.find(
            self.pool, public_id_value=deal["deal_id"],
            requester_discord_id=111)
        self.assertEqual(participant["seller_discord_id"], "111")
        # Searchable from another guild (no guild restriction).
        with self.assertRaises(ValueError):
            await registry.find(
                self.pool, public_id_value="bogus",
                requester_discord_id=111)

    async def test_central_record_and_outbox(self):
        record = await registry.register_record(
            self.pool, record_type="VEHICLE",
            related_table="vehicle_listings",
            related_id=self.sale_id, origin_guild_id=960002,
            owner_discord_id=111, title="BMW M5", status="ACTIVE")
        self.assertTrue(
            record["public_id"].startswith("KAT-VEH-"))
        found = await registry.find(
            self.pool, public_id_value=record["public_id"],
            requester_discord_id=999)
        self.assertEqual(found["title"], "BMW M5")
        pending = await registry.pending_announcements(self.pool)
        self.assertTrue(pending)


if __name__ == "__main__":
    unittest.main()
