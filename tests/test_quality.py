"""V33 quality tests."""
import os, unittest, uuid
import asyncpg
from kat_market.services import quality, registry
TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")

@unittest.skipUnless(TEST_DATABASE_URL, "no test db")
class QualityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        os.environ["KAT_GLOBAL_OWNER_IDS"] = "900001"
        self.pool = await asyncpg.create_pool(TEST_DATABASE_URL, min_size=1, max_size=4)
        self.sale_id = int(uuid.uuid4().int % 10**9) + 5000
    async def asyncTearDown(self):
        await self.pool.close()
    async def test_review_and_price_and_emergency(self):
        deal = await registry.register_verified_deal(
            self.pool, sale_record_id=self.sale_id, category="CAR",
            item_name="BMW M5", seller_discord_id=111,
            buyer_discord_id=222, origin_guild_id=980001,
            final_price=15000000)
        review = await quality.submit_review(
            self.pool, deal_id=deal["deal_id"],
            reviewer_discord_id=222, reviewee_discord_id=111,
            rating=5, comment="Smooth")
        self.assertEqual(review["rating"], 5)
        with self.assertRaises(ValueError):
            await quality.submit_review(
                self.pool, deal_id=deal["deal_id"],
                reviewer_discord_id=222, reviewee_discord_id=111,
                rating=5)
        with self.assertRaises(PermissionError):
            await quality.submit_review(
                self.pool, deal_id=deal["deal_id"],
                reviewer_discord_id=999, reviewee_discord_id=111,
                rating=1)
        prices = await quality.price_intelligence(
            self.pool, category="CAR", item_query="BMW")
        self.assertGreaterEqual(prices["samples"], 1)
        rep = await quality.reputation(self.pool, user_discord_id=111)
        self.assertGreaterEqual(rep["reviews"], 1)
        with self.assertRaises(PermissionError):
            await quality.set_emergency(
                self.pool, control_key="MAINTENANCE", paused=True,
                actor_id=111)
        await quality.set_emergency(
            self.pool, control_key="MAINTENANCE", paused=True,
            actor_id="900001")
        self.assertTrue(await quality.is_paused(
            self.pool, control_key="MAINTENANCE"))
        await quality.set_emergency(
            self.pool, control_key="MAINTENANCE", paused=False,
            actor_id="900001")
