"""V14 multi-server isolation tests (3 guilds, disposable PG)."""

import os
import unittest
import uuid

import asyncpg

from kat_market.services import multi_server as ms
from kat_market.services.staff_permissions import (
    configure_role_permission, has_permission,
)

TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")

# Guild A = original, B = second server, C = attacker server.
A, B, C = 910001, 910002, 910003


@unittest.skipUnless(TEST_DATABASE_URL, "KAT_TEST_DATABASE_URL not set")
class MultiServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = await asyncpg.create_pool(
            TEST_DATABASE_URL, min_size=1, max_size=4)
        for gid, name in ((A, "KAT Original"), (B, "Second"),
                          (C, "Attacker")):
            await ms.register_guild(
                self.pool, guild_id=gid, guild_name=name,
                owner_discord_id=1, member_count=100)

    async def asyncTearDown(self):
        await self.pool.close()

    async def test_registration_pending_and_idempotent(self):
        server = await ms.get_server(self.pool, A)
        self.assertIn(server["server_status"],
                      ("PENDING_SETUP", "ACTIVE"))
        again = await ms.register_guild(
            self.pool, guild_id=A, guild_name="KAT Original",
            owner_discord_id=1, event_type="SERVER_SYNCED")
        self.assertEqual(again["guild_id"], str(A))
        await ms.complete_setup(self.pool, guild_id=A)
        self.assertEqual(
            (await ms.get_server(self.pool, A))["server_status"],
            "ACTIVE")
        # Re-register must not reset ACTIVE back to pending.
        await ms.register_guild(
            self.pool, guild_id=A, guild_name="KAT Original",
            event_type="SERVER_SYNCED")
        self.assertEqual(
            (await ms.get_server(self.pool, A))["server_status"],
            "ACTIVE")

    async def test_settings_channels_features_isolated(self):
        await ms.update_settings(
            self.pool, guild_id=A, display_name="Alpha",
            language="hi", timezone="Asia/Kolkata")
        await ms.update_settings(
            self.pool, guild_id=B, display_name="Beta",
            language="en", timezone="UTC")
        self.assertEqual(
            (await ms.get_server(self.pool, A))["display_name"],
            "Alpha")
        self.assertEqual(
            (await ms.get_server(self.pool, B))["display_name"],
            "Beta")
        await ms.set_channel_binding(
            self.pool, guild_id=A, channel_key="VEHICLE_LISTINGS",
            channel_id=111, actor_discord_id=1)
        await ms.set_channel_binding(
            self.pool, guild_id=B, channel_key="VEHICLE_LISTINGS",
            channel_id=222, actor_discord_id=2)
        self.assertEqual(
            (await ms.list_channel_bindings(self.pool, A))
            ["VEHICLE_LISTINGS"], "111")
        self.assertEqual(
            (await ms.list_channel_bindings(self.pool, B))
            ["VEHICLE_LISTINGS"], "222")
        await ms.set_feature(
            self.pool, guild_id=A, feature="EVENTS", enabled=False,
            actor_discord_id=1)
        self.assertFalse(
            await ms.is_feature_enabled(self.pool, A, "EVENTS"))
        self.assertTrue(
            await ms.is_feature_enabled(self.pool, B, "EVENTS"))
        self.assertFalse(
            await ms.is_feature_enabled(self.pool, B, "WHATSAPP"))

    async def test_staff_permission_does_not_transfer(self):
        await configure_role_permission(
            self.pool, guild_id=A, actor_discord_id=1,
            actor_hierarchy=100, discord_role_id=777,
            role_key="ROLE_777", display_name="Reviewer",
            permission_key="VEHICLE_REVIEW", hierarchy_level=50)
        self.assertTrue(await has_permission(
            self.pool, guild_id=A, user_id=42, role_ids=[777],
            permission_key="VEHICLE_REVIEW", is_administrator=False))
        # Same role ID in guild C grants nothing.
        self.assertFalse(await has_permission(
            self.pool, guild_id=C, user_id=42, role_ids=[777],
            permission_key="VEHICLE_REVIEW", is_administrator=False))

    async def test_suspend_one_guild_others_unaffected(self):
        await ms.complete_setup(self.pool, guild_id=B)
        await ms.suspend_server(
            self.pool, guild_id=C, actor_discord_id=1,
            reason="test")
        self.assertTrue(await ms.is_suspended(self.pool, C))
        self.assertFalse(await ms.is_suspended(self.pool, A))
        self.assertFalse(await ms.is_suspended(self.pool, B))
        await ms.reactivate_server(self.pool, guild_id=C)
        self.assertFalse(await ms.is_suspended(self.pool, C))

    async def test_leave_rejoin_preserves_and_reset_keeps_records(
            self):
        ref = f"MS-{uuid.uuid4().hex[:8]}"
        async with self.pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO donations (guild_id, "
                "donor_discord_id, amount, payment_reference, "
                "status) VALUES ($1,'42',100,$2,"
                "'PENDING_VERIFICATION')", str(A), ref)
        await ms.disconnect_guild(
            self.pool, guild_id=A, guild_name="KAT Original")
        self.assertEqual(
            (await ms.get_server(self.pool, A))["server_status"],
            "DISCONNECTED")
        await ms.register_guild(
            self.pool, guild_id=A, guild_name="KAT Original",
            event_type="BOT_ADDED")
        await ms.reset_configuration(self.pool, guild_id=A)
        async with self.pool.acquire() as conn:
            count = await conn.fetchval(
                "SELECT COUNT(*) FROM donations "
                "WHERE guild_id=$1 AND payment_reference=$2",
                str(A), ref)
            other = await conn.fetchval(
                "SELECT COUNT(*) FROM donations "
                "WHERE guild_id=$1 AND payment_reference=$2",
                str(C), ref)
        self.assertEqual(count, 1)   # record preserved
        self.assertEqual(other, 0)   # not visible to guild C

    async def test_storage_key_namespaced_and_safe(self):
        key = ms.storage_key(A, "listings", 5, "../../evil.png")
        self.assertEqual(
            key, f"guilds/{A}/listings/5/evil.png")
        with self.assertRaises(ValueError):
            ms.storage_key(A, "secrets", 5, "x.png")

    async def test_maintenance_toggle(self):
        await ms.set_maintenance(
            self.pool, enabled=True, actor_discord_id=1)
        self.assertTrue(await ms.maintenance_enabled(self.pool))
        await ms.set_maintenance(
            self.pool, enabled=False, actor_discord_id=1)
        self.assertFalse(await ms.maintenance_enabled(self.pool))


if __name__ == "__main__":
    unittest.main()
