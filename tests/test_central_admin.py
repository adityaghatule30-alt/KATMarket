"""V20 central admin tests (three-guild isolation)."""

import os
import unittest
import uuid

import asyncpg

from kat_market.services import central_admin

TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")
ADMIN, A, B = 960001, 960002, 960003
ACTOR = 777


@unittest.skipUnless(TEST_DATABASE_URL, "KAT_TEST_DATABASE_URL not set")
class CentralAdminTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = await asyncpg.create_pool(
            TEST_DATABASE_URL, min_size=1, max_size=4)

    async def asyncTearDown(self):
        await self.pool.close()

    async def test_three_guild_routing_isolation(self):
        await central_admin.set_admin_guild(
            self.pool, guild_id=ADMIN, actor_discord_id=ACTOR)
        self.assertEqual(
            await central_admin.get_admin_guild(self.pool), ADMIN)
        # Independent publication channels per partner.
        await central_admin.set_binding(
            self.pool, guild_id=A, channel_key="VEHICLE_LISTINGS",
            channel_id=1111, actor_discord_id=ACTOR)
        await central_admin.set_binding(
            self.pool, guild_id=B, channel_key="VEHICLE_LISTINGS",
            channel_id=2222, actor_discord_id=ACTOR)
        self.assertEqual(
            (await central_admin.bindings(self.pool, A))
            ["VEHICLE_LISTINGS"], "1111")
        self.assertEqual(
            (await central_admin.bindings(self.pool, B))
            ["VEHICLE_LISTINGS"], "2222")
        # Central review routing with category fallback to MAIN.
        await central_admin.set_binding(
            self.pool, guild_id=ADMIN, channel_key="REVIEW_MAIN",
            channel_id=3333, actor_discord_id=ACTOR)
        route = await central_admin.resolve_review_channel(
            self.pool, category="CARS")
        self.assertEqual(route["admin_guild_id"], ADMIN)
        self.assertEqual(route["channel_id"], 3333)
        await central_admin.set_binding(
            self.pool, guild_id=ADMIN, channel_key="REVIEW_CARS",
            channel_id=4444, actor_discord_id=ACTOR)
        route = await central_admin.resolve_review_channel(
            self.pool, category="CARS")
        self.assertEqual(route["channel_id"], 4444)
        # Status dashboard data.
        status = await central_admin.config_status(
            self.pool, guild_id=A)
        self.assertEqual(status["channels"]["CARS"], "CONFIGURED")
        self.assertEqual(status["channels"]["SKINS"], "MISSING")
        self.assertFalse(status["is_central_admin"])
        # Clear binding.
        await central_admin.clear_binding(
            self.pool, guild_id=A, channel_key="VEHICLE_LISTINGS",
            actor_discord_id=ACTOR)
        status = await central_admin.config_status(
            self.pool, guild_id=A)
        self.assertEqual(status["channels"]["CARS"], "MISSING")
        with self.assertRaises(ValueError):
            await central_admin.set_binding(
                self.pool, guild_id=A, channel_key="BOGUS",
                channel_id=1, actor_discord_id=ACTOR)


if __name__ == "__main__":
    unittest.main()
