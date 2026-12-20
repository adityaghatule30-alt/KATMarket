import os, unittest, uuid
import asyncpg
from kat_market.services import rewards
TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")
@unittest.skipUnless(TEST_DATABASE_URL, "no test db")
class RewardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = await asyncpg.create_pool(TEST_DATABASE_URL, min_size=1, max_size=4)
        self.guild = int(uuid.uuid4().int % 10**8) + 1
        self.user = self.guild + 7
    async def asyncTearDown(self):
        await self.pool.close()
    async def test_rewards_idempotent(self):
        first = await rewards.award_approved_listing(
            self.pool, guild_id=self.guild, user_discord_id=self.user, listing_id=424242)
        second = await rewards.award_approved_listing(
            self.pool, guild_id=self.guild, user_discord_id=self.user, listing_id=424242)
        self.assertTrue(first); self.assertFalse(second)
        cat = await rewards.award_catalogue_contribution(
            self.pool, guild_id=self.guild, user_discord_id=self.user, catalogue_id=313131)
        self.assertTrue(cat)
        balance = await self.pool.fetchval(
            "SELECT balance FROM coin_wallets WHERE guild_id=$1 AND discord_user_id=$2",
            str(self.guild), str(self.user))
        self.assertEqual(int(balance), 150)
