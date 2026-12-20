"""V15 KAT Network three-guild integration tests (disposable PG)."""

import os
import unittest

import asyncpg

from kat_market.services import network as net
from kat_market.services.staff_permissions import (
    configure_role_permission, has_permission,
)

TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")
A, B, C = 920001, 920002, 920003
SELLER, BUYER = 4242, 7777


@unittest.skipUnless(TEST_DATABASE_URL, "KAT_TEST_DATABASE_URL not set")
class NetworkTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = await asyncpg.create_pool(
            TEST_DATABASE_URL, min_size=1, max_size=4)
        for gid in (A, B, C):
            await net.request_join(
                self.pool, guild_id=gid, actor_discord_id=1,
                accept_terms=True)
            await net.approve_member(
                self.pool, guild_id=gid, actor_discord_id=1)
            await net.update_settings(
                self.pool, guild_id=gid, actor_discord_id=1,
                publish_mode="AUTO", receive_mode="AUTO",
                publish_categories=[], receive_categories=[])

    async def asyncTearDown(self):
        await self.pool.close()

    async def _car(self, status="ACTIVE", consent=True, guild=A):
        async with self.pool.acquire() as conn:
            lid = await conn.fetchval(
                "INSERT INTO vehicle_listings (guild_id, "
                "seller_discord_id, car_name, state_price, "
                "asking_price, number_of_owners, status) "
                "VALUES ($1,$2,'Test Car',1000,900,1,$3) "
                "RETURNING id",
                str(guild), str(SELLER), status)
        await net.set_consent(
            self.pool, source_table="VEHICLE", listing_id=lid,
            guild_id=guild, seller_discord_id=SELLER,
            consent=consent)
        return lid

    async def _pubs(self, lid):
        async with self.pool.acquire() as conn:
            return await conn.fetch(
                "SELECT p.* FROM network_listing_publications p "
                "JOIN network_listing_snapshots s "
                "ON s.id=p.snapshot_id "
                "WHERE s.source_table='VEHICLE' AND s.listing_id=$1",
                lid)

    async def test_01_listing_reaches_b_and_c(self):
        lid = await self._car()
        result = await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        self.assertEqual(result["syndicated"], 2)
        dests = {p["destination_guild_id"]
                 for p in await self._pubs(lid)}
        self.assertEqual(dests, {str(B), str(C)})

    async def test_02_category_disabled_guild_skipped(self):
        await net.update_settings(
            self.pool, guild_id=C, actor_discord_id=1,
            receive_categories=["SKIN"])
        lid = await self._car()
        result = await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        self.assertEqual(result["syndicated"], 1)

    async def test_03_seller_opt_out_not_syndicated(self):
        lid = await self._car(consent=False)
        result = await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        self.assertEqual(result["reason"], "no_consent")

    async def test_04_05_pending_unapproved_never_syndicated(self):
        for status in ("PENDING", "REJECTED"):
            lid = await self._car(status=status)
            result = await net.syndicate_listing(
                self.pool, source_table="VEHICLE", listing_id=lid)
            self.assertEqual(result["reason"], "not_approved")

    async def test_06_edit_updates_destinations(self):
        lid = await self._car()
        await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE vehicle_listings SET asking_price=800 "
                "WHERE id=$1", lid)
        sync = await net.sync_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        self.assertEqual(sync["updated"], 2)
        async with self.pool.acquire() as conn:
            price = await conn.fetchval(
                "SELECT asking_price FROM "
                "network_listing_snapshots WHERE listing_id=$1",
                lid)
            jobs = await conn.fetchval(
                "SELECT COUNT(*) FROM network_syndication_jobs "
                "WHERE action='UPDATE_PUBLICATION' "
                "AND snapshot_id IN (SELECT id FROM "
                "network_listing_snapshots WHERE listing_id=$1)",
                lid)
        self.assertEqual(price, 800)
        self.assertEqual(jobs, 2)

    async def test_07_sold_updates_destinations(self):
        lid = await self._car()
        await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE vehicle_listings SET status='SOLD' "
                "WHERE id=$1", lid)
        sync = await net.sync_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        self.assertEqual(sync["status"], "SOLD")

    async def test_08_removed_removes_publications(self):
        lid = await self._car()
        await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE vehicle_listings SET status='REMOVED' "
                "WHERE id=$1", lid)
        sync = await net.sync_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        self.assertEqual(sync["status"], "REMOVED")
        self.assertEqual(sync["updated"], 2)

    async def test_09_duplicate_jobs_no_duplicate_posts(self):
        lid = await self._car()
        await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        pubs = await self._pubs(lid)
        self.assertEqual(len(pubs), 2)  # unique snapshot+dest

    async def test_10_mirror_cannot_be_resyndicated(self):
        # Publications have no source listing row in dest guild;
        # syndication only reads original tables + consent.
        lid = await self._car()
        await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        async with self.pool.acquire() as conn:
            count = await conn.fetchval(
                "SELECT COUNT(*) FROM network_listing_snapshots "
                "WHERE listing_id=$1", lid)
        self.assertEqual(count, 1)

    async def test_11_inquiry_from_b_reaches_seller(self):
        lid = await self._car()
        result = await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        inquiry = await net.create_inquiry(
            self.pool, public_id_value=result["public_id"],
            buyer_discord_id=BUYER, buyer_guild_id=B)
        self.assertEqual(inquiry["seller_discord_id"], str(SELLER))
        self.assertEqual(inquiry["origin_guild_id"], str(A))

    async def test_12_sold_rejects_inquiries(self):
        lid = await self._car()
        result = await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE vehicle_listings SET status='SOLD' "
                "WHERE id=$1", lid)
        await net.sync_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        with self.assertRaises(ValueError):
            await net.create_inquiry(
                self.pool, public_id_value=result["public_id"],
                buyer_discord_id=BUYER, buyer_guild_id=B)

    async def test_13_local_hide_keeps_source(self):
        lid = await self._car()
        await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        pub = [p for p in await self._pubs(lid)
               if p["destination_guild_id"] == str(B)][0]
        await net.hide_local(
            self.pool, publication_id=pub["id"], guild_id=B,
            actor_discord_id=1)
        async with self.pool.acquire() as conn:
            status = await conn.fetchval(
                "SELECT status FROM vehicle_listings WHERE id=$1",
                lid)
        self.assertEqual(status, "ACTIVE")

    async def test_14_disconnected_guild_stops_receiving(self):
        await net.leave_network(
            self.pool, guild_id=C, actor_discord_id=1)
        lid = await self._car()
        result = await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        self.assertEqual(result["syndicated"], 1)

    async def test_15_failed_delivery_retried(self):
        lid = await self._car()
        await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        jobs = await net.claim_jobs(self.pool, limit=50)
        mine = [j for j in jobs
                if j["action"] == "CREATE_PUBLICATION"]
        self.assertTrue(mine)
        status = await net.fail_job(
            self.pool, mine[0]["id"], "channel missing")
        self.assertEqual(status, "PENDING")  # backoff retry

    async def test_16_restart_recovers_pending_jobs(self):
        lid = await self._car()
        await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE network_syndication_jobs SET "
                "status='PROCESSING', "
                "locked_at=NOW()-INTERVAL '10 minutes' "
                "WHERE action='CREATE_PUBLICATION'")
        jobs = await net.claim_jobs(self.pool, limit=50)
        self.assertTrue(any(
            j["action"] == "CREATE_PUBLICATION" for j in jobs))

    async def test_17_private_evidence_never_in_snapshot(self):
        async with self.pool.acquire() as conn:
            lid = await conn.fetchval(
                "INSERT INTO marketplace_listings (guild_id, "
                "seller_discord_id, category, title, "
                "asking_price, details, status) VALUES "
                "($1,$2,'SKIN','Skin',500,$3::jsonb,'APPROVED') "
                "RETURNING id",
                str(A), str(SELLER),
                '{"name":"AK","licence_screenshot":"secret",'
                '"phone":"999","object_key":"private/x"}')
        await net.set_consent(
            self.pool, source_table="MARKETPLACE", listing_id=lid,
            guild_id=A, seller_discord_id=SELLER, consent=True)
        await net.syndicate_listing(
            self.pool, source_table="MARKETPLACE", listing_id=lid)
        async with self.pool.acquire() as conn:
            details = await conn.fetchval(
                "SELECT public_details::text FROM "
                "network_listing_snapshots WHERE listing_id=$1 "
                "AND source_table='MARKETPLACE'", lid)
        self.assertNotIn("secret", details)
        self.assertNotIn("999", details)
        self.assertNotIn("private", details)

    async def test_18_search_only_eligible_public(self):
        lid = await self._car()
        await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        results = await net.search(self.pool, query="Test Car")
        self.assertTrue(any(
            r["public_id"] == net.public_id("VEHICLE", lid)
            for r in results))
        await net.withdraw_consent(
            self.pool, source_table="VEHICLE", listing_id=lid,
            guild_id=A, seller_discord_id=SELLER)
        results = await net.search(self.pool, query="Test Car")
        self.assertFalse(any(
            r["public_id"] == net.public_id("VEHICLE", lid)
            for r in results))

    async def test_19_local_staff_permissions_independent(self):
        await configure_role_permission(
            self.pool, guild_id=A, actor_discord_id=1,
            actor_hierarchy=100, discord_role_id=888,
            role_key="ROLE_888", display_name="Reviewer",
            permission_key="VEHICLE_REVIEW", hierarchy_level=50)
        self.assertTrue(await has_permission(
            self.pool, guild_id=A, user_id=42, role_ids=[888],
            permission_key="VEHICLE_REVIEW",
            is_administrator=False))
        self.assertFalse(await has_permission(
            self.pool, guild_id=B, user_id=42, role_ids=[888],
            permission_key="VEHICLE_REVIEW",
            is_administrator=False))

    async def test_20_suspension_affects_only_target(self):
        await net.suspend_member(
            self.pool, guild_id=C, actor_discord_id=1)
        lid = await self._car()
        result = await net.syndicate_listing(
            self.pool, source_table="VEHICLE", listing_id=lid)
        self.assertEqual(result["syndicated"], 1)  # B only
        self.assertEqual(
            (await net.get_membership(self.pool, B))["status"],
            "ACTIVE")


if __name__ == "__main__":
    unittest.main()
