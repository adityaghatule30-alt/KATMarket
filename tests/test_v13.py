"""V13 tests: granular permissions, community hub, integrity."""

import os
import uuid
import unittest

import asyncpg

from kat_market.services import community
from kat_market.services.staff_permissions import (
    configure_role_permission,
    has_permission,
    set_member_override,
)

TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")


@unittest.skipUnless(
    TEST_DATABASE_URL, "KAT_TEST_DATABASE_URL not set")
class V13PostgresTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = await asyncpg.create_pool(
            TEST_DATABASE_URL, min_size=1, max_size=3)

    async def asyncTearDown(self):
        await self.pool.close()

    async def test_vehicle_reviewer_isolation(self):
        await configure_role_permission(
            self.pool, guild_id=100, actor_discord_id=1,
            actor_hierarchy=100, discord_role_id=555,
            role_key="ROLE_555", display_name="Vehicle Reviewer",
            permission_key="VEHICLE_REVIEW", hierarchy_level=50)
        base = dict(guild_id=100, user_id=42, role_ids=[555],
                    is_administrator=False)
        self.assertTrue(await has_permission(
            self.pool, permission_key="VEHICLE_REVIEW", **base))
        for denied in ("DONATION_REVIEW", "MIDDLEMAN_MANAGE",
                       "SECURITY_MANAGE", "STAFF_MANAGE",
                       "ECONOMY_MANAGE", "TICKET_MANAGE"):
            self.assertFalse(await has_permission(
                self.pool, permission_key=denied, **base), denied)
        # DENY override wins over role grant.
        await set_member_override(
            self.pool, guild_id=100, actor_discord_id=1,
            target_discord_id=42, permission_key="VEHICLE_REVIEW",
            effect="DENY")
        self.assertFalse(await has_permission(
            self.pool, permission_key="VEHICLE_REVIEW", **base))
        await set_member_override(
            self.pool, guild_id=100, actor_discord_id=1,
            target_discord_id=42, permission_key="VEHICLE_REVIEW",
            effect="CLEAR")
        self.assertTrue(await has_permission(
            self.pool, permission_key="VEHICLE_REVIEW", **base))
        # Hierarchy guard.
        with self.assertRaises(ValueError):
            await configure_role_permission(
                self.pool, guild_id=100, actor_discord_id=42,
                actor_hierarchy=50, discord_role_id=556,
                role_key="ROLE_556", display_name="X",
                permission_key="STAFF_MANAGE", hierarchy_level=50)

    async def test_community_donation_ad_help_privacy(self):
        ref = f"UTR-V13-{uuid.uuid4().hex[:8]}"
        donation = await community.submit_donation(
            self.pool, guild_id=100, donor_discord_id=42,
            amount=500, payment_reference=ref)
        self.assertEqual(
            donation["status"], "PENDING_VERIFICATION")
        with self.assertRaises(ValueError):
            await community.submit_donation(
                self.pool, guild_id=100, donor_discord_id=43,
                amount=500, payment_reference=ref)
        reviewed = await community.review_donation(
            self.pool, guild_id=100, donation_id=donation["id"],
            reviewer_discord_id=1, status="CONFIRMED")
        self.assertEqual(reviewed["status"], "CONFIRMED")

        with self.assertRaises(ValueError):
            await community.submit_advertisement(
                self.pool, guild_id=100, advertiser_discord_id=42,
                category="Cars", title="Free nitro",
                description="scam",
                destination_url="https://discord-gift.example.com")
        ad = await community.submit_advertisement(
            self.pool, guild_id=100, advertiser_discord_id=42,
            category="Cars", title="Car sale",
            description="Good car",
            destination_url="https://example.com/car")
        self.assertEqual(ad["status"], "PENDING_REVIEW")

        articles = await community.help_articles(
            self.pool, guild_id=100, query="middleman")
        self.assertTrue(articles)

        mine = await community.my_requests(
            self.pool, guild_id=100, user_id=42)
        self.assertEqual(mine["confirmed_donations"], 1)
        other = await community.my_requests(
            self.pool, guild_id=100, user_id=999)
        self.assertEqual(other["donations"], [])
        self.assertEqual(other["advertisements"], [])
