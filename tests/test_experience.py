"""V18 experience tests."""

import os
import unittest
import uuid

import asyncpg

from kat_market import ui
from kat_market.services import experience

TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")
G = 940001
USER = int(uuid.uuid4().int % 10**12) + 1000


class ExperienceUnitTests(unittest.TestCase):
    def test_levels_and_personality(self):
        self.assertEqual(experience.level_for_xp(0), 1)
        self.assertGreater(experience.level_for_xp(10000), 10)
        self.assertTrue(ui.greeting())
        self.assertIn("cats", ui.empty_state("generic"))


@unittest.skipUnless(TEST_DATABASE_URL, "KAT_TEST_DATABASE_URL not set")
class ExperienceDbTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = await asyncpg.create_pool(
            TEST_DATABASE_URL, min_size=1, max_size=4)

    async def asyncTearDown(self):
        await self.pool.close()

    async def test_xp_idempotent_no_farming(self):
        key = f"test:{uuid.uuid4().hex}"
        first = await experience.award_xp(
            self.pool, guild_id=G, user_discord_id=USER,
            source="verified_sale", idempotency_key=key)
        second = await experience.award_xp(
            self.pool, guild_id=G, user_discord_id=USER,
            source="verified_sale", idempotency_key=key)
        self.assertEqual(first["awarded"], 150)
        self.assertEqual(second["awarded"], 0)
        self.assertTrue(second["duplicate"])
        with self.assertRaises(ValueError):
            await experience.award_xp(
                self.pool, guild_id=G, user_discord_id=USER,
                source="spam", idempotency_key=key + "x")

    async def test_achievements_unlock_once(self):
        stats = {"active_listings": 2, "verified_sales": 1,
                 "wishlist": 6, "events_attended": 1,
                 "inventory_items": 3}
        unlocked = await experience.check_achievements(
            self.pool, guild_id=G, user_discord_id=USER, stats=stats)
        again = await experience.check_achievements(
            self.pool, guild_id=G, user_discord_id=USER, stats=stats)
        self.assertTrue(unlocked)
        self.assertEqual(again, [])
        rows = await experience.achievements(
            self.pool, guild_id=G, user_discord_id=USER)
        self.assertGreaterEqual(len(rows), 10)


if __name__ == "__main__":
    unittest.main()
