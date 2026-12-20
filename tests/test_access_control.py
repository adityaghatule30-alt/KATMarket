"""V28 access control cross-guild tests."""

import os
import unittest
import uuid

import asyncpg

from kat_market.services import access_control as ac

TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")
CREATOR = "900001"


@unittest.skipUnless(TEST_DATABASE_URL, "KAT_TEST_DATABASE_URL not set")
class AccessControlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        os.environ["KAT_GLOBAL_OWNER_IDS"] = CREATOR
        self.pool = await asyncpg.create_pool(
            TEST_DATABASE_URL, min_size=1, max_size=4)
        base = int(uuid.uuid4().int % 10**8)
        self.guild_a, self.guild_b = base + 1, base + 2
        self.owner_a, self.owner_b = base + 11, base + 12

    async def asyncTearDown(self):
        await self.pool.close()

    async def _approve(self, guild, owner):
        app = await ac.apply_for_server(
            self.pool, applicant_discord_id=owner,
            applicant_username="owner", guild_id=guild,
            guild_name=f"G{guild}", description="d", purpose="p")
        await ac.decide_application(
            self.pool, application_id=app["id"],
            approver_id=CREATOR, approve=True)
        return app

    async def test_cross_guild_isolation(self):
        await self._approve(self.guild_a, self.owner_a)
        await self._approve(self.guild_b, self.owner_b)
        self.assertTrue(await ac.can_manage_server(
            self.pool, guild_id=self.guild_a,
            user_discord_id=self.owner_a))
        self.assertFalse(await ac.can_manage_server(
            self.pool, guild_id=self.guild_b,
            user_discord_id=self.owner_a))
        self.assertFalse(await ac.can_manage_server(
            self.pool, guild_id=self.guild_a,
            user_discord_id=self.owner_b))
        self.assertTrue(await ac.can_manage_server(
            self.pool, guild_id=self.guild_b,
            user_discord_id=CREATOR))
        # Unregistered admin has no rights.
        self.assertFalse(await ac.can_manage_server(
            self.pool, guild_id=self.guild_a,
            user_discord_id=777777))

    async def test_delegation_and_transfer(self):
        await self._approve(self.guild_a, self.owner_a)
        staff = self.owner_a + 100
        await ac.delegate(
            self.pool, guild_id=self.guild_a,
            owner_id=self.owner_a, user_discord_id=staff,
            permission="LOCAL_EVENT_MANAGE")
        self.assertTrue(await ac.can_manage_server(
            self.pool, guild_id=self.guild_a,
            user_discord_id=staff,
            permission="LOCAL_EVENT_MANAGE"))
        self.assertFalse(await ac.can_manage_server(
            self.pool, guild_id=self.guild_a,
            user_discord_id=staff))
        transfer = await ac.request_transfer(
            self.pool, guild_id=self.guild_a,
            from_id=self.owner_a, to_id=self.owner_b)
        with self.assertRaises(PermissionError):
            await ac.approve_transfer(
                self.pool, transfer_id=transfer["id"],
                approver_id=staff)
        await ac.approve_transfer(
            self.pool, transfer_id=transfer["id"],
            approver_id=CREATOR)
        self.assertFalse(await ac.can_manage_server(
            self.pool, guild_id=self.guild_a,
            user_discord_id=self.owner_a))
        self.assertTrue(await ac.can_manage_server(
            self.pool, guild_id=self.guild_a,
            user_discord_id=self.owner_b))


if __name__ == "__main__":
    unittest.main()
