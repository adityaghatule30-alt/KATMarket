"""Migration compatibility against a legacy-schema PostgreSQL.

Skipped unless KAT_TEST_DATABASE_URL points at a disposable test
database (for example a temporary Neon branch -- never production):

    set KAT_TEST_DATABASE_URL=postgresql://...   (Windows CMD)
    python -m pytest tests/test_migration_postgres.py -q

The test builds the legacy Neon schema (role_key/display_name staff
tables with the (guild_id, role_key) foreign key, staff_discord_id
reviews, effect-based overrides) in its own schema, seeds legacy
records, applies every migration twice, and then exercises the real
asyncpg service functions against it.
"""

import os
import asyncio
import unittest
from pathlib import Path

import asyncpg

from kat_market.services.staff_permissions import (
    configure_vehicle_review_role,
    has_vehicle_review_permission,
)
from kat_market.services.discord_actions import (
    MAX_ATTEMPTS,
    claim_due_actions,
    enqueue_action,
    mark_action_done,
    mark_action_failed,
)
from kat_market.services.catalogue import (
    add_alias,
    add_wishlist,
    expire_wishlist_entries,
    find_catalogue,
    get_or_create_catalogue,
    match_wishlist_for_listing,
    renew_wishlist,
    search_catalogue,
    staff_correct_catalogue,
)
from kat_market.services import economy as economy_service
from kat_market.services import partner_staff as partner_service
from kat_market.services import support as support_service
from kat_market.ai.companion import ask_kat, update_settings
from kat_market.services import ops as ops_service
from kat_market.services import whatsapp as whatsapp_service
from kat_market.services import events as events_service
from kat_market.services.middleman import (
    accept_offer,
    apply_middleman,
    confirm_deal,
    decide_application,
    dispute_deal,
    feature_enabled,
    offer_deal,
    request_deal,
    set_availability,
)
from kat_market.services.security import (
    decide_appeal,
    public_scammer_list,
    research_player,
    review_intel,
    staff_transition,
    submit_appeal,
    submit_intel,
    submit_report,
)
from kat_market.services.marketplace_listings import (
    create_listing_atomic,
    decide_listing as decide_market_listing,
    edit_car_price,
    edit_listing,
    expire_due_listings,
    mark_sold,
    price_history,
    renew_listing,
    search_cars,
    search_listings,
)
from kat_market.services.vehicle_reviews import (
    check_submission_limits,
    create_vehicle_listing_atomic,
    decide_listing,
    get_listing_images,
)

TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")
SCHEMA = "kat_test_legacy"

LEGACY_SCHEMA = """
CREATE TABLE vehicle_listings (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    seller_discord_id VARCHAR(32) NOT NULL,
    car_name VARCHAR(100) NOT NULL,
    state_price BIGINT NOT NULL CHECK (state_price > 0),
    asking_price BIGINT NOT NULL CHECK (asking_price > 0),
    number_of_owners SMALLINT NOT NULL CHECK (number_of_owners >= 1),
    submission_channel_id VARCHAR(32),
    review_channel_id VARCHAR(32),
    public_channel_id VARCHAR(32),
    public_message_id VARCHAR(32),
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE vehicle_listing_images (
    id BIGSERIAL PRIMARY KEY,
    listing_id BIGINT NOT NULL REFERENCES vehicle_listings (id),
    image_type VARCHAR(32) NOT NULL,
    bucket_name VARCHAR(100) NOT NULL,
    object_key TEXT NOT NULL,
    original_filename VARCHAR(255),
    content_type VARCHAR(100),
    file_size_bytes BIGINT,
    uploaded_by_discord_id VARCHAR(32)
);
CREATE TABLE vehicle_listing_reviews (
    id BIGSERIAL PRIMARY KEY,
    listing_id BIGINT NOT NULL REFERENCES vehicle_listings (id),
    staff_discord_id VARCHAR(32) NOT NULL,
    decision VARCHAR(20) NOT NULL,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE staff_role_configs (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    role_key VARCHAR(64) NOT NULL,
    discord_role_id VARCHAR(32) NOT NULL,
    display_name VARCHAR(100) NOT NULL,
    hierarchy_level SMALLINT NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_by_discord_id VARCHAR(32),
    UNIQUE (guild_id, role_key)
);
CREATE TABLE staff_role_permissions (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    role_key VARCHAR(64) NOT NULL,
    permission_key VARCHAR(64) NOT NULL,
    granted_by_discord_id VARCHAR(32),
    UNIQUE (guild_id, role_key, permission_key),
    FOREIGN KEY (guild_id, role_key)
        REFERENCES staff_role_configs (guild_id, role_key)
);
CREATE TABLE staff_members (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    staff_title VARCHAR(100),
    appointed_by_discord_id VARCHAR(32),
    appointed_at TIMESTAMPTZ,
    UNIQUE (guild_id, discord_user_id)
);
CREATE TABLE staff_permission_overrides (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    discord_user_id VARCHAR(32) NOT NULL,
    permission_key VARCHAR(64) NOT NULL,
    effect VARCHAR(10) NOT NULL CHECK (effect IN ('ALLOW', 'DENY')),
    changed_by_discord_id VARCHAR(32),
    UNIQUE (guild_id, discord_user_id, permission_key)
);
CREATE TABLE staff_audit_logs (
    id BIGSERIAL PRIMARY KEY,
    guild_id VARCHAR(32) NOT NULL,
    actor_discord_id VARCHAR(32) NOT NULL,
    action_key VARCHAR(100) NOT NULL,
    target_type VARCHAR(50),
    target_id VARCHAR(64),
    reason TEXT,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE server_channel_bindings (
    guild_id VARCHAR(32) NOT NULL,
    channel_key VARCHAR(64) NOT NULL,
    discord_channel_id VARCHAR(32) NOT NULL,
    PRIMARY KEY (guild_id, channel_key)
);
"""


@unittest.skipUnless(
    TEST_DATABASE_URL,
    "KAT_TEST_DATABASE_URL not set (use a disposable Neon branch)",
)
class LegacyMigrationPostgresTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = await asyncpg.create_pool(
            dsn=TEST_DATABASE_URL,
            min_size=1,
            max_size=5,
            server_settings={"search_path": SCHEMA},
        )
        async with self.pool.acquire() as connection:
            await connection.execute(
                f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"
            )
            await connection.execute(f"CREATE SCHEMA {SCHEMA}")
            await connection.execute(LEGACY_SCHEMA)
            # Legacy records that must retain their meaning.
            await connection.execute(
                """
                INSERT INTO vehicle_listings (
                    id, guild_id, seller_discord_id, car_name,
                    state_price, asking_price, number_of_owners,
                    review_channel_id, public_channel_id,
                    public_message_id, status
                ) VALUES
                    (7, '100', '200', 'BMW 987', 5000000, 6500000,
                     2, '300', '500', '600', 'PENDING'),
                    (8, '100', '200', 'Audi A4', 4000000, 4500000,
                     1, '300', '500', '602', 'PENDING'),
                    (9, '100', '200', 'Kia Rio', 3000000, 3200000,
                     3, '300', '500', '603', 'APPROVED')
                """
            )
            await connection.execute(
                """
                INSERT INTO staff_audit_logs (
                    guild_id, actor_discord_id, action_key,
                    target_type, target_id, details
                ) VALUES (
                    '100', '200', 'VEHICLE_SUBMITTED',
                    'VEHICLE_LISTING', '7',
                    '{"review_channel_id": "300",
                      "review_message_id": "400"}'::jsonb
                )
                """
            )
            # Legacy review record: staff_discord_id only, no
            # guild_id / reviewer_discord_id columns yet.
            await connection.execute(
                """
                INSERT INTO vehicle_listing_reviews (
                    listing_id, staff_discord_id, decision
                ) VALUES (9, '802', 'APPROVED')
                """
            )
            await connection.execute(
                """
                INSERT INTO staff_members (
                    guild_id, discord_user_id, status, staff_title,
                    appointed_by_discord_id, appointed_at
                ) VALUES (
                    '100', '802', 'ACTIVE', 'Market Staff',
                    '999', NOW()
                )
                """
            )
            await connection.execute(
                """
                INSERT INTO staff_permission_overrides (
                    guild_id, discord_user_id, permission_key,
                    effect, changed_by_discord_id
                ) VALUES
                    ('100', '800', 'VEHICLE_REVIEW', 'DENY', '999'),
                    ('100', '801', 'VEHICLE_REVIEW', 'ALLOW', '999')
                """
            )

    async def asyncTearDown(self):
        async with self.pool.acquire() as connection:
            await connection.execute(
                f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"
            )
        await self.pool.close()

    async def _apply_migrations(self):
        migrations_dir = (
            Path(__file__).resolve().parents[1] / "migrations"
        )
        async with self.pool.acquire() as connection:
            for path in sorted(migrations_dir.glob("*.sql")):
                sql = "\n".join(
                    line
                    for line in path.read_text(
                        encoding="utf-8"
                    ).splitlines()
                    if line.strip().upper() not in {"BEGIN;", "COMMIT;"}
                )
                async with connection.transaction():
                    await connection.execute(sql)

    async def test_legacy_schema_migration_and_services(self):
        # Apply twice: migration must be idempotent.
        await self._apply_migrations()
        await self._apply_migrations()

        async with self.pool.acquire() as connection:
            # Legacy overrides backfilled, meaning preserved.
            overrides = {
                row["discord_user_id"]: dict(row)
                for row in await connection.fetch(
                    "SELECT * FROM staff_permission_overrides"
                )
            }
            self.assertEqual(overrides["800"]["effect"], "DENY")
            self.assertFalse(overrides["800"]["is_allowed"])
            self.assertEqual(
                overrides["800"]["changed_by_discord_id"], "999"
            )
            self.assertEqual(
                overrides["800"]["configured_by_discord_id"], "999"
            )
            self.assertEqual(overrides["801"]["effect"], "ALLOW")
            self.assertTrue(overrides["801"]["is_allowed"])

            # Review message ID backfilled from the audit log.
            review_message_id = await connection.fetchval(
                "SELECT review_message_id FROM vehicle_listings "
                "WHERE id = 7"
            )
            self.assertEqual(review_message_id, "400")

            # Legacy review guild/reviewer backfilled from listing.
            legacy_review = await connection.fetchrow(
                "SELECT * FROM vehicle_listing_reviews "
                "WHERE listing_id = 9"
            )
            self.assertEqual(legacy_review["guild_id"], "100")
            self.assertEqual(legacy_review["staff_discord_id"], "802")
            self.assertEqual(legacy_review["reviewer_discord_id"], "802")

            # Legacy staff member preserved and synced.
            legacy_member = await connection.fetchrow(
                "SELECT * FROM staff_members "
                "WHERE discord_user_id = '802'"
            )
            self.assertEqual(legacy_member["status"], "ACTIVE")
            self.assertTrue(legacy_member["is_active"])
            self.assertEqual(legacy_member["staff_title"], "Market Staff")
            self.assertEqual(
                legacy_member["appointed_by_discord_id"], "999"
            )
            self.assertIsNotNone(legacy_member["appointed_at"])

            # number_of_owners CHECK >= 1 retained after migration.
            with self.assertRaises(asyncpg.CheckViolationError):
                async with connection.transaction():
                    await connection.execute(
                        """
                        INSERT INTO vehicle_listings (
                            guild_id, seller_discord_id, car_name,
                            state_price, asking_price, number_of_owners
                        ) VALUES ('100', '200', 'Zero Owner', 1, 1, 0)
                        """
                    )

            # The legacy foreign key still exists.
            fk_count = await connection.fetchval(
                """
                SELECT COUNT(*)
                FROM pg_constraint
                WHERE conrelid = 'staff_role_permissions'::regclass
                  AND confrelid = 'staff_role_configs'::regclass
                  AND contype = 'f'
                """
            )
            self.assertGreaterEqual(fk_count, 1)

        # Staff setup populates every legacy-required column.
        await configure_vehicle_review_role(
            self.pool,
            guild_id=100,
            role_id=700,
            actor_discord_id=999,
            display_name="Market Staff",
        )
        async with self.pool.acquire() as connection:
            config = await connection.fetchrow(
                "SELECT * FROM staff_role_configs "
                "WHERE guild_id = '100' AND role_key = 'VEHICLE_REVIEWER'"
            )
            self.assertEqual(config["discord_role_id"], "700")
            self.assertEqual(config["created_by_discord_id"], "999")
            self.assertEqual(config["display_name"], "Market Staff")
            self.assertIsNotNone(config["hierarchy_level"])
            self.assertTrue(config["is_active"])
            permission = await connection.fetchrow(
                "SELECT * FROM staff_role_permissions "
                "WHERE guild_id = '100' "
                "AND role_key = 'VEHICLE_REVIEWER' "
                "AND permission_key = 'VEHICLE_REVIEW'"
            )
            self.assertEqual(permission["granted_by_discord_id"], "999")
            self.assertEqual(
                permission["configured_by_discord_id"], "999"
            )
            self.assertEqual(permission["discord_role_id"], "700")

        # Permission checks honour role + legacy overrides.
        self.assertTrue(
            await has_vehicle_review_permission(
                self.pool,
                guild_id=100,
                user_id=802,
                role_ids=[700],
                is_administrator=False,
            )
        )
        self.assertFalse(
            await has_vehicle_review_permission(
                self.pool,
                guild_id=100,
                user_id=800,
                role_ids=[700],
                is_administrator=False,
            )
        )
        self.assertTrue(
            await has_vehicle_review_permission(
                self.pool,
                guild_id=100,
                user_id=801,
                role_ids=[],
                is_administrator=False,
            )
        )
        self.assertFalse(
            await has_vehicle_review_permission(
                self.pool,
                guild_id=100,
                user_id=803,
                role_ids=[555],
                is_administrator=False,
            )
        )

        # Approval populates staff_discord_id and reviewer_discord_id.
        outcome = await decide_listing(
            self.pool,
            listing_id=7,
            guild_id=100,
            reviewer_discord_id=802,
            decision="APPROVED",
        )
        self.assertEqual(outcome.outcome, "approved")
        duplicate = await decide_listing(
            self.pool,
            listing_id=7,
            guild_id=100,
            reviewer_discord_id=802,
            decision="APPROVED",
        )
        self.assertEqual(duplicate.outcome, "already_decided")

        rejected = await decide_listing(
            self.pool,
            listing_id=8,
            guild_id=100,
            reviewer_discord_id=802,
            decision="REJECTED",
            reason="Licence screenshot is unreadable",
        )
        self.assertEqual(rejected.outcome, "rejected")

        async with self.pool.acquire() as connection:
            reviews = await connection.fetch(
                "SELECT * FROM vehicle_listing_reviews ORDER BY listing_id"
            )
            self.assertEqual(len(reviews), 3)
            for review in reviews:
                self.assertEqual(review["staff_discord_id"], "802")
                self.assertEqual(review["reviewer_discord_id"], "802")
            audits = await connection.fetch(
                "SELECT action_key FROM staff_audit_logs "
                "WHERE action_key LIKE 'VEHICLE_%' "
                "AND action_key != 'VEHICLE_SUBMITTED' ORDER BY id"
            )
            self.assertEqual(
                [row["action_key"] for row in audits],
                [
                    "VEHICLE_REVIEW_ROLE_CONFIGURED",
                    "VEHICLE_APPROVED",
                    "VEHICLE_REJECTED",
                ],
            )

    async def test_queue_scoping_and_marketplace_milestone_b(self):
        await self._apply_migrations()
        await self._apply_migrations()

        # Queue: listing/guild scoping on both claim branches,
        # stale locks, max attempts and manual retry.
        for guild_id, listing_id in ((100, 7), (100, 8), (200, 7)):
            await enqueue_action(
                self.pool, guild_id=guild_id, listing_id=listing_id,
                action_type="SELLER_DM",
                dedupe_key=f"test:{guild_id}:{listing_id}:dm",
                payload={"decision": "APPROVED"},
            )
        claimed = await claim_due_actions(
            self.pool, listing_id=7, guild_id=100)
        self.assertEqual(len(claimed), 1)
        self.assertEqual(claimed[0]["guild_id"], "100")
        # Expire its processing lock; scoped claim reclaims only it.
        async with self.pool.acquire() as connection:
            await connection.execute(
                "UPDATE discord_action_queue "
                "SET locked_at = NOW() - INTERVAL '11 minutes' "
                "WHERE dedupe_key = 'test:100:7:dm'")
        claimed = await claim_due_actions(
            self.pool, listing_id=7, guild_id=100)
        self.assertEqual(len(claimed), 1)
        self.assertEqual(claimed[0]["total_attempts"], 2)
        # Exhaust attempts: automatic claim stops, manual retry resets.
        async with self.pool.acquire() as connection:
            await connection.execute(
                "UPDATE discord_action_queue SET status='FAILED', "
                "attempts=$1, next_attempt_at=NOW() - INTERVAL '1 hour' "
                "WHERE dedupe_key='test:100:7:dm'", MAX_ATTEMPTS)
        self.assertEqual(
            await claim_due_actions(
                self.pool, listing_id=7, guild_id=100), [])
        await enqueue_action(
            self.pool, guild_id=100, listing_id=7,
            action_type="SELLER_DM", dedupe_key="test:100:7:dm",
            payload={"decision": "APPROVED"}, manual_retry=True)
        claimed = await claim_due_actions(
            self.pool, listing_id=7, guild_id=100)
        self.assertEqual(len(claimed), 1)
        self.assertEqual(claimed[0]["attempts"], 1)
        self.assertGreaterEqual(claimed[0]["total_attempts"], 3)
        await mark_action_done(
            self.pool, action_id=claimed[0]["id"],
            delivery_message_id=4242)
        async with self.pool.acquire() as connection:
            row = await connection.fetchrow(
                "SELECT * FROM discord_action_queue "
                "WHERE dedupe_key='test:100:7:dm'")
            self.assertEqual(row["delivery_message_id"], "4242")
            self.assertIsNotNone(row["delivered_at"])

        # Concurrent vehicle submissions: advisory lock means only
        # one of two simultaneous identical submissions succeeds.
        async def submit_car():
            return await create_vehicle_listing_atomic(
                self.pool, guild_id=100, seller_discord_id=555,
                car_name="Concurrent Car", state_price=1000,
                asking_price=2000, number_of_owners=1,
                submission_channel_id=1, review_channel_id=300,
                public_channel_id=500,
                images=[
                    {"image_type": "CAR_SCREENSHOT",
                     "bucket_name": "kat-market-media",
                     "object_key": "vehicles/100/x/car.png",
                     "original_filename": "car.png",
                     "content_type": "image/png",
                     "file_size_bytes": 10},
                    {"image_type": "LICENSE_SCREENSHOT",
                     "bucket_name": "kat-market-media",
                     "object_key": "vehicles/100/x/licence.png",
                     "original_filename": "licence.png",
                     "content_type": "image/png",
                     "file_size_bytes": 10},
                ])
        results = await asyncio.gather(
            submit_car(), submit_car(), return_exceptions=True)
        successes = [r for r in results if isinstance(r, int)]
        failures = [r for r in results if isinstance(r, ValueError)]
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), 1)

        # Milestone B categories end-to-end at service level.
        image = [{
            "image_type": "LISTING_SCREENSHOT",
            "bucket_name": "kat-market-media",
            "object_key": "market/skin/100/a/0.png",
            "original_filename": "skin.png",
            "content_type": "image/png", "file_size_bytes": 10,
            "is_public": True,
        }]
        skin_id = await create_listing_atomic(
            self.pool, guild_id=100, seller_discord_id=600,
            category="SKIN", subcategory=None, title="Dragon Skin",
            asking_price=50000, details={}, images=image,
            review_channel_id=300, public_channel_id=500)
        decided = await decide_market_listing(
            self.pool, listing_id=skin_id, guild_id=100,
            reviewer_discord_id=802, decision="APPROVED")
        self.assertEqual(decided["status"], "APPROVED")
        rows, total = await search_listings(
            self.pool, guild_id=100, category="SKIN", query="dragon")
        self.assertEqual(total, 1)
        edited = await edit_listing(
            self.pool, listing_id=skin_id, guild_id=100,
            seller_discord_id=600, new_price=45000)
        self.assertEqual(edited["status"], "PENDING")  # re-review
        history = await price_history(
            self.pool, category="SKIN", listing_id=skin_id)
        self.assertEqual([h["new_price"] for h in history],
                         [50000, 45000])
        await decide_market_listing(
            self.pool, listing_id=skin_id, guild_id=100,
            reviewer_discord_id=802, decision="APPROVED")
        sold = await mark_sold(
            self.pool, listing_id=skin_id, guild_id=100,
            seller_discord_id=600, sold_price=44000)
        self.assertEqual(sold["status"], "SOLD")
        self.assertFalse(sold["sale_verified"])
        async with self.pool.acquire() as connection:
            sale = await connection.fetchrow(
                "SELECT * FROM listing_sale_records "
                "WHERE category='SKIN' AND listing_id=$1", skin_id)
            self.assertFalse(sale["verified"])
            self.assertEqual(sale["status"], "SELLER_MARKED")

        # Business duplicate key includes location: same type/price
        # in another location is allowed.
        biz_image = image + [{
            "image_type": "PROFIT_SCREENSHOT",
            "bucket_name": "kat-market-media",
            "object_key": f"market/business/100/a/{i}.png",
            "original_filename": f"profit-{i}.png",
            "content_type": "image/png", "file_size_bytes": 10,
            "is_public": False,
        } for i in range(10)]
        for seller, location in ((601, "Downtown"), (601, "Harbor")):
            await create_listing_atomic(
                self.pool, guild_id=100, seller_discord_id=seller,
                category="BUSINESS", subcategory="24/7 Store",
                title="24/7 Store", asking_price=900000,
                details={"location": location, "daily_revenue": 5000},
                images=biz_image, review_channel_id=300,
                public_channel_id=500)
            async with self.pool.acquire() as connection:
                await connection.execute(
                    "UPDATE marketplace_listings "
                    "SET created_at = NOW() - INTERVAL '2 minutes' "
                    "WHERE seller_discord_id='601'")

        # Property + Other + expiry/renewal.
        prop_id = await create_listing_atomic(
            self.pool, guild_id=100, seller_discord_id=602,
            category="PROPERTY", subcategory="House",
            title="Villa", asking_price=2000000,
            details={"property_number": "42"}, images=image,
            review_channel_id=300, public_channel_id=500)
        await decide_market_listing(
            self.pool, listing_id=prop_id, guild_id=100,
            reviewer_discord_id=802, decision="APPROVED")
        async with self.pool.acquire() as connection:
            await connection.execute(
                "UPDATE marketplace_listings "
                "SET expires_at = NOW() - INTERVAL '1 day' "
                "WHERE id=$1", prop_id)
        self.assertGreaterEqual(await expire_due_listings(self.pool), 1)
        renewed = await renew_listing(
            self.pool, listing_id=prop_id, guild_id=100,
            seller_discord_id=602)
        self.assertEqual(renewed["status"], "APPROVED")

        # Cars search/edit/sold.
        cars, car_total = await search_cars(
            self.pool, guild_id=100, query="kia",
            statuses=("APPROVED",))
        self.assertEqual(car_total, 1)
        edited_car = await edit_car_price(
            self.pool, listing_id=9, guild_id=100,
            seller_discord_id=200, new_price=3100000)
        self.assertEqual(edited_car["status"], "PENDING")


    async def test_catalogue_and_wishlist_milestone_c(self):
        await self._apply_migrations()
        await self._apply_migrations()
        entry, conflict = await get_or_create_catalogue(
            self.pool, guild_id=100, name="BMW 987",
            state_price=5000000, actor_discord_id=999)
        self.assertFalse(conflict)
        again, conflict = await get_or_create_catalogue(
            self.pool, guild_id=100, name="bmw 987",
            state_price=6000000, actor_discord_id=200)
        self.assertEqual(again["id"], entry["id"])
        self.assertTrue(conflict)
        # Conflicting price was NOT silently overwritten.
        self.assertEqual(int(again["state_price"]), 5000000)
        corrected = await staff_correct_catalogue(
            self.pool, guild_id=100, catalogue_id=entry["id"],
            actor_discord_id=999, state_price=5500000)
        self.assertEqual(int(corrected["state_price"]), 5500000)
        await add_alias(
            self.pool, guild_id=100, catalogue_id=entry["id"],
            alias="Beemer", actor_discord_id=999)
        found = await find_catalogue(
            self.pool, guild_id=100, query="beemer")
        self.assertEqual(found["id"], entry["id"])
        self.assertIsNone(await find_catalogue(
            self.pool, guild_id=200, query="beemer"))
        results = await search_catalogue(
            self.pool, guild_id=100, query="beem")
        self.assertEqual(len(results), 1)

        wish = await add_wishlist(
            self.pool, guild_id=100, user_discord_id=300,
            query="Beemer", max_price=7000000)
        self.assertEqual(wish["catalogue_id"], entry["id"])
        with self.assertRaises(ValueError):
            await add_wishlist(
                self.pool, guild_id=100, user_discord_id=300,
                query="beemer")
        matches = await match_wishlist_for_listing(
            self.pool, guild_id=100, listing_id=7,
            car_name="BMW 987", asking_price=6500000,
            catalogue_id=entry["id"], seller_discord_id=200)
        self.assertEqual(len(matches), 1)
        # Duplicate alert prevented.
        matches = await match_wishlist_for_listing(
            self.pool, guild_id=100, listing_id=7,
            car_name="BMW 987", asking_price=6500000,
            catalogue_id=entry["id"], seller_discord_id=200)
        self.assertEqual(matches, [])
        # Price above max does not match a new listing.
        matches = await match_wishlist_for_listing(
            self.pool, guild_id=100, listing_id=8,
            car_name="BMW 987", asking_price=9000000,
            catalogue_id=entry["id"], seller_discord_id=200)
        self.assertEqual(matches, [])
        # Expiry + renew.
        async with self.pool.acquire() as connection:
            await connection.execute(
                "UPDATE wishlist_entries "
                "SET expires_at = NOW() - INTERVAL '1 day' "
                "WHERE id=$1", wish["id"])
        expired = await expire_wishlist_entries(self.pool)
        self.assertEqual(len(expired), 1)
        renewed = await renew_wishlist(
            self.pool, guild_id=100, user_discord_id=300,
            entry_id=wish["id"])
        self.assertEqual(renewed["status"], "ACTIVE")


    async def test_security_center_milestone_d(self):
        await self._apply_migrations()
        await self._apply_migrations()
        report = await submit_report(
            self.pool, guild_id=100, reporter_discord_id=300,
            category="Non-delivery",
            description="Paid for a car and never received it.",
            accused_discord_id=400, accused_username="scammer#1",
            ingame_name="BadGuy", ingame_id="12345",
            related_listing_id=7,
            evidence=[{
                "bucket_name": "kat-market-media",
                "object_key": "security/100/300/a/0.png",
                "original_filename": "proof.png",
                "content_type": "image/png", "file_size_bytes": 10,
            }])
        self.assertEqual(report["status"], "REPORTED")
        # A report alone never appears publicly.
        self.assertEqual(
            await public_scammer_list(self.pool, guild_id=100), [])
        self.assertEqual(
            await research_player(
                self.pool, guild_id=100, query="12345"), [])
        staff_view = await research_player(
            self.pool, guild_id=100, query="12345", staff=True)
        self.assertEqual(len(staff_view), 1)
        # Cannot confirm without investigation.
        with self.assertRaises(ValueError):
            await staff_transition(
                self.pool, guild_id=100, report_id=report["id"],
                staff_discord_id=802, new_status="CONFIRMED",
                reason="looks guilty")
        await staff_transition(
            self.pool, guild_id=100, report_id=report["id"],
            staff_discord_id=802, new_status="UNDER_INVESTIGATION",
            reason="evidence received")
        confirmed = await staff_transition(
            self.pool, guild_id=100, report_id=report["id"],
            staff_discord_id=802, new_status="CONFIRMED",
            reason="evidence verified")
        self.assertEqual(confirmed["status"], "CONFIRMED")
        public = await public_scammer_list(self.pool, guild_id=100)
        self.assertEqual(len(public), 1)
        self.assertNotIn("reporter_discord_id", public[0])
        self.assertNotIn("description", public[0])
        # Appeal overturn clears the case.
        appeal = await submit_appeal(
            self.pool, guild_id=100, report_id=report["id"],
            appellant_discord_id=400,
            reason="I delivered the car, here is proof.")
        decided = await decide_appeal(
            self.pool, guild_id=100, appeal_id=appeal["id"],
            staff_discord_id=802, overturn=True,
            reason="delivery proof verified")
        self.assertEqual(decided["status"], "OVERTURNED")
        self.assertEqual(
            await public_scammer_list(self.pool, guild_id=100), [])
        # Intel lifecycle.
        intel = await submit_intel(
            self.pool, guild_id=100, submitter_discord_id=301,
            note="Same in-game ID seen on a second account name.",
            subject_ingame_id="12345")
        reviewed = await review_intel(
            self.pool, guild_id=100, intel_id=intel["id"],
            staff_discord_id=802, accept=True, note="useful")
        self.assertEqual(reviewed["status"], "ACCEPTED")
        # Cross-server isolation.
        self.assertEqual(
            await research_player(
                self.pool, guild_id=200, query="12345",
                staff=True), [])


    async def test_middleman_milestone_e(self):
        await self._apply_migrations()
        await self._apply_migrations()
        # Money models gated off by default.
        for flag in ("real_money_trading", "guarantee_fund",
                     "contribution_20_percent", "deposit_10_90"):
            self.assertFalse(await feature_enabled(
                self.pool, guild_id=100, flag_key=flag))
        for applicant in (700, 701):
            app = await apply_middleman(
                self.pool, guild_id=100,
                applicant_discord_id=applicant,
                character_screenshot_keys=["a", "b", "c"],
                phone_number="+91 9999999999",
                deposit_amount=100000, deposit_proof_key="proof")
            await decide_application(
                self.pool, guild_id=100, application_id=app["id"],
                staff_discord_id=802, approve=True, reason="verified")
            await set_availability(
                self.pool, guild_id=100,
                user_discord_id=applicant, available=True)
        async with self.pool.acquire() as connection:
            liability = await connection.fetchval(
                "SELECT SUM(amount) FROM collateral_ledger "
                "WHERE guild_id='100'")
            self.assertEqual(int(liability), 200000)
        async with self.pool.acquire() as connection:
            skin_row = await connection.fetchrow(
                "SELECT id, seller_discord_id FROM "
                "marketplace_listings WHERE category='SKIN' "
                "ORDER BY id LIMIT 1")
        if skin_row is None:
            async with self.pool.acquire() as connection:
                skin_id2 = await connection.fetchval(
                    "INSERT INTO marketplace_listings (guild_id, "
                    "seller_discord_id, category, title, "
                    "asking_price, status) VALUES ('100','600',"
                    "'SKIN','Test Skin',45000,'APPROVED') "
                    "RETURNING id")
            skin_row = {"id": skin_id2, "seller_discord_id": "600"}
        deal = await request_deal(
            self.pool, guild_id=100, buyer_discord_id=300,
            seller_discord_id=int(skin_row["seller_discord_id"]),
            amount=500000, category="SKIN",
            listing_id=skin_row["id"])
        offer = await offer_deal(
            self.pool, guild_id=100, deal_id=deal["id"])
        self.assertIsNotNone(offer)
        # Both middlemen hold pending offers for the race test.
        async with self.pool.acquire() as connection:
            for mm in (700, 701):
                await connection.execute(
                    "INSERT INTO deal_offers (guild_id, deal_id, "
                    "middleman_discord_id, expires_at) VALUES "
                    "('100',$1,$2,NOW()+INTERVAL '10 minutes') "
                    "ON CONFLICT DO NOTHING",
                    deal["id"], str(mm))
        # Race: both middlemen accept; exactly one wins.
        results = await asyncio.gather(
            accept_offer(self.pool, guild_id=100,
                         deal_id=deal["id"], middleman_discord_id=700),
            accept_offer(self.pool, guild_id=100,
                         deal_id=deal["id"], middleman_discord_id=701),
            return_exceptions=True)
        wins = [r for r in results if isinstance(r, dict)]
        self.assertEqual(len(wins), 1)
        winner = int(wins[0]["middleman_discord_id"])
        loser = 701 if winner == 700 else 700
        # Winner cannot take a second active deal.
        deal2 = await request_deal(
            self.pool, guild_id=100, buyer_discord_id=301,
            seller_discord_id=201, amount=1000)
        with self.assertRaises(ValueError):
            await accept_offer(
                self.pool, guild_id=100, deal_id=deal2["id"],
                middleman_discord_id=winner)
        async with self.pool.acquire() as connection:
            await connection.execute(
                "INSERT INTO deal_offers (guild_id, deal_id, "
                "middleman_discord_id, expires_at) VALUES "
                "('100',$1,$2,NOW()+INTERVAL '10 minutes')",
                deal2["id"], str(loser))
        assigned2 = await accept_offer(
            self.pool, guild_id=100, deal_id=deal2["id"],
            middleman_discord_id=loser)
        disputed = await dispute_deal(
            self.pool, guild_id=100, deal_id=deal2["id"],
            actor_discord_id=301, reason="seller not responding")
        self.assertEqual(disputed["status"], "DISPUTED")
        # Four confirmations complete deal 1 + verified sale.
        for actor, role in ((300, "buyer"), (int(skin_row["seller_discord_id"]), "seller"),
                            (winner, "middleman"), (802, "staff")):
            final = await confirm_deal(
                self.pool, guild_id=100, deal_id=deal["id"],
                actor_discord_id=actor, role=role)
        self.assertEqual(final["status"], "COMPLETED")
        async with self.pool.acquire() as connection:
            sale = await connection.fetchrow(
                "SELECT * FROM listing_sale_records "
                "WHERE category='SKIN' AND listing_id=1 "
                "AND verified=TRUE")
            self.assertIsNotNone(sale)
            self.assertEqual(int(sale["sold_price"]), 500000)


    async def test_economy_and_events_milestone_f(self):
        await self._apply_migrations()
        await self._apply_migrations()
        # Daily + duplicate blocked.
        daily = await economy_service.claim_daily(
            self.pool, guild_id=100, user_discord_id=300)
        self.assertEqual(daily["amount"], 100)
        with self.assertRaises(ValueError):
            await economy_service.claim_daily(
                self.pool, guild_id=100, user_discord_id=300)
        # Idempotent credit applies once.
        await economy_service.credit(
            self.pool, guild_id=100, user_discord_id=300, amount=500,
            entry_type="EARNED", idempotency_key="test-credit-1")
        _row, applied = await economy_service.credit(
            self.pool, guild_id=100, user_discord_id=300, amount=500,
            entry_type="EARNED", idempotency_key="test-credit-1")
        self.assertFalse(applied)
        wallet = await economy_service.get_wallet(
            self.pool, guild_id=100, user_discord_id=300)
        self.assertEqual(int(wallet["balance"]), 600)
        # Transfer + double-spend prevention.
        await economy_service.transfer(
            self.pool, guild_id=100, sender_id=300, receiver_id=301,
            amount=200, idempotency_key="test-transfer-1")
        with self.assertRaises(ValueError):
            await economy_service.transfer(
                self.pool, guild_id=100, sender_id=300,
                receiver_id=301, amount=200,
                idempotency_key="test-transfer-1")
        with self.assertRaises(ValueError):
            await economy_service.transfer(
                self.pool, guild_id=100, sender_id=300,
                receiver_id=301, amount=99999,
                idempotency_key="test-transfer-2")
        # Concurrent spends: only one 400-coin spend succeeds.
        results = await asyncio.gather(
            economy_service.transfer(
                self.pool, guild_id=100, sender_id=300,
                receiver_id=302, amount=400,
                idempotency_key="race-a"),
            economy_service.transfer(
                self.pool, guild_id=100, sender_id=300,
                receiver_id=303, amount=400,
                idempotency_key="race-b"),
            return_exceptions=True)
        self.assertEqual(
            len([r for r in results if isinstance(r, dict)]), 1)
        # Redeem once per user.
        code = await economy_service.create_redeem_code(
            self.pool, guild_id=100, amount=250,
            staff_discord_id=802, max_uses=2)
        await economy_service.redeem_code(
            self.pool, guild_id=100, user_discord_id=304, code=code)
        with self.assertRaises(ValueError):
            await economy_service.redeem_code(
                self.pool, guild_id=100, user_discord_id=304,
                code=code)
        # Shop purchase + inventory; frozen wallet blocked.
        item = await economy_service.add_shop_item(
            self.pool, guild_id=100, name="VIP Badge",
            price_coins=100)
        await economy_service.buy_shop_item(
            self.pool, guild_id=100, user_discord_id=304,
            item_id=item["id"], idempotency_key="shop-test-1")
        self.assertEqual(len(await economy_service.inventory(
            self.pool, guild_id=100, user_discord_id=304)), 1)
        await economy_service.set_frozen(
            self.pool, guild_id=100, user_discord_id=304,
            frozen=True, staff_discord_id=802, reason="review")
        with self.assertRaises(ValueError):
            await economy_service.transfer(
                self.pool, guild_id=100, sender_id=304,
                receiver_id=305, amount=10,
                idempotency_key="frozen-test")
        # Events: approval, one registration, winner, auction.
        from datetime import datetime, timedelta, timezone
        starts = datetime.now(timezone.utc) + timedelta(hours=2)
        event = await events_service.create_event(
            self.pool, guild_id=100, host_discord_id=300,
            event_type="GIVEAWAY", title="Coin Giveaway",
            starts_at=starts, rewards="Host provides prize")
        with self.assertRaises(ValueError):
            await events_service.register(
                self.pool, guild_id=100, event_id=event["id"],
                user_discord_id=301)
        await events_service.decide_event(
            self.pool, guild_id=100, event_id=event["id"],
            staff_discord_id=802, approve=True)
        await events_service.register(
            self.pool, guild_id=100, event_id=event["id"],
            user_discord_id=301)
        with self.assertRaises(ValueError):
            await events_service.register(
                self.pool, guild_id=100, event_id=event["id"],
                user_discord_id=301)
        completed = await events_service.pick_winner(
            self.pool, guild_id=100, event_id=event["id"],
            staff_discord_id=802)
        self.assertEqual(completed["winner_discord_id"], "301")
        auction = await events_service.create_event(
            self.pool, guild_id=100, host_discord_id=300,
            event_type="AUCTION", title="Car Auction",
            starts_at=datetime.now(timezone.utc)
            + timedelta(minutes=30))
        await events_service.decide_event(
            self.pool, guild_id=100, event_id=auction["id"],
            staff_discord_id=802, approve=True)
        await events_service.place_bid(
            self.pool, guild_id=100, event_id=auction["id"],
            bidder_discord_id=301, amount=1000)
        with self.assertRaises(ValueError):
            await events_service.place_bid(
                self.pool, guild_id=100, event_id=auction["id"],
                bidder_discord_id=302, amount=1050)
        await events_service.place_bid(
            self.pool, guild_id=100, event_id=auction["id"],
            bidder_discord_id=302, amount=1100)
        highest = await events_service.highest_bid(
            self.pool, event_id=auction["id"])
        self.assertEqual(int(highest["amount"]), 1100)


    async def test_partner_and_staff_milestone_g(self):
        await self._apply_migrations()
        await self._apply_migrations()
        await partner_service.partner_setup(
            self.pool, guild_id=200, channel_id=900,
            categories=["MARKETPLACE", "CONFIRMED_SCAM_ALERTS"],
            actor_discord_id=999)
        # Unverified partners receive nothing.
        self.assertEqual(await partner_service.queue_partner_feed(
            self.pool, feed_category="MARKETPLACE",
            source_type="LISTING", source_id=1,
            exclude_guild_id=100), 0)
        await partner_service.verify_partner(
            self.pool, guild_id=200, staff_discord_id=802)
        self.assertEqual(await partner_service.queue_partner_feed(
            self.pool, feed_category="MARKETPLACE",
            source_type="LISTING", source_id=1,
            exclude_guild_id=100), 1)
        # Duplicate delivery prevented.
        self.assertEqual(await partner_service.queue_partner_feed(
            self.pool, feed_category="MARKETPLACE",
            source_type="LISTING", source_id=1,
            exclude_guild_id=100), 0)
        # Category not selected receives nothing.
        self.assertEqual(await partner_service.queue_partner_feed(
            self.pool, feed_category="SKIN_INFO",
            source_type="LISTING", source_id=2,
            exclude_guild_id=100), 0)
        pending = await partner_service.pending_deliveries(self.pool)
        self.assertEqual(len(pending), 1)
        # Analytics + audit search run against real tables.
        summary = await partner_service.analytics_summary(
            self.pool, guild_id=100)
        self.assertIn("verified_sales", summary)
        self.assertEqual(summary["partners_verified"], 1)
        audits = await partner_service.audit_search(
            self.pool, guild_id=200, query="PARTNER")
        self.assertTrue(any(
            a["action_key"] == "PARTNER_VERIFIED" for a in audits))
        # Hierarchy-safe appointments.
        with self.assertRaises(ValueError):
            await partner_service.appoint_staff(
                self.pool, guild_id=100, actor_discord_id=802,
                actor_hierarchy=50, target_discord_id=600,
                role_key="ADMINISTRATOR")
        appointed = await partner_service.appoint_staff(
            self.pool, guild_id=100, actor_discord_id=802,
            actor_hierarchy=90, target_discord_id=600,
            role_key="MARKETPLACE_STAFF")
        self.assertEqual(appointed["hierarchy_level"], 80)
        with self.assertRaises(ValueError):
            await partner_service.remove_staff(
                self.pool, guild_id=100, actor_discord_id=601,
                actor_hierarchy=80, target_discord_id=600,
                target_hierarchy=80)
        removed = await partner_service.remove_staff(
            self.pool, guild_id=100, actor_discord_id=802,
            actor_hierarchy=90, target_discord_id=600,
            target_hierarchy=80, reason="inactive")
        self.assertFalse(removed["is_active"])


    async def test_ai_and_support_milestone_h(self):
        await self._apply_migrations()
        await self._apply_migrations()
        # AI without provider key: transparent fallback, usage logged.
        reply = await ask_kat(
            self.pool, guild_id=100, user_discord_id=300,
            channel_id=900, question="any cars for sale?")
        self.assertIn("KAT AI", reply)
        # Off mode blocks.
        await update_settings(
            self.pool, guild_id=100, actor_discord_id=802,
            mode="off")
        from kat_market.ai import companion
        companion._last_user.clear()
        companion._last_channel.clear()
        with self.assertRaises(ValueError):
            await ask_kat(
                self.pool, guild_id=100, user_discord_id=301,
                channel_id=901, question="hello?")
        await update_settings(
            self.pool, guild_id=100, actor_discord_id=802,
            mode="mention", daily_budget=1)
        companion._last_user.clear()
        companion._last_channel.clear()
        with self.assertRaises(ValueError):
            await ask_kat(
                self.pool, guild_id=100, user_discord_id=302,
                channel_id=902, question="budget test")
        # Support workflow end-to-end.
        report = await support_service.submit_report(
            self.pool, guild_id=100, reporter_discord_id=300,
            title="Listing image broken",
            description="My car screenshot does not load.")
        self.assertEqual(report["status"], "SUBMITTED")
        await support_service.add_message(
            self.pool, guild_id=100, report_id=report["id"],
            author_discord_id=802, content="Looking into it.",
            is_staff=True)
        await support_service.staff_update(
            self.pool, guild_id=100, report_id=report["id"],
            staff_discord_id=802, status="RESOLVED",
            resolution="Image re-uploaded")
        reopened = await support_service.member_confirm(
            self.pool, guild_id=100, report_id=report["id"],
            reporter_discord_id=300, worked=False)
        self.assertEqual(reopened["status"], "UNDER_REVIEW")
        await support_service.staff_update(
            self.pool, guild_id=100, report_id=report["id"],
            staff_discord_id=802, status="RESOLVED",
            resolution="Fixed properly")
        closed = await support_service.member_confirm(
            self.pool, guild_id=100, report_id=report["id"],
            reporter_discord_id=300, worked=True)
        self.assertEqual(closed["status"], "CLOSED")
        messages = await support_service.report_messages(
            self.pool, guild_id=100, report_id=report["id"])
        self.assertGreaterEqual(len(messages), 2)


    async def test_whatsapp_and_ops_milestone_i(self):
        await self._apply_migrations()
        await self._apply_migrations()
        # Webhook signature verification.
        import hashlib, hmac
        payload = b'{"entry":[]}'
        signature = "sha256=" + hmac.new(
            b"test-secret", payload, hashlib.sha256).hexdigest()
        self.assertTrue(whatsapp_service.verify_webhook_signature(
            payload, signature, app_secret="test-secret"))
        self.assertFalse(whatsapp_service.verify_webhook_signature(
            payload, "sha256=bad", app_secret="test-secret"))
        # Opt-in required; unconfigured sending skips safely.
        result = await whatsapp_service.send_template(
            self.pool, guild_id=100, discord_user_id=300,
            template_name="deal_update")
        self.assertEqual(result["status"], "SKIPPED")
        await whatsapp_service.set_optin(
            self.pool, guild_id=100, discord_user_id=300,
            phone_number="+919999999999", opted_in=True)
        result = await whatsapp_service.send_template(
            self.pool, guild_id=100, discord_user_id=300,
            template_name="deal_update", parameters=["42"])
        self.assertEqual(result["status"], "SKIPPED")
        self.assertEqual(result["reason"], "not configured")
        # Redaction removes secrets and connection strings.
        redacted = ops_service.redact(
            "token=abc123 postgresql://user:pass@host/db "
            "password: hunter2")
        self.assertNotIn("abc123", redacted)
        self.assertNotIn("hunter2", redacted)
        self.assertNotIn("user:pass", redacted)
        # Health + stuck + orphan report run on real tables.
        health = await ops_service.health_check(self.pool)
        self.assertEqual(health["database"], "ok")
        self.assertFalse(health["whatsapp_configured"])
        stuck = await ops_service.stuck_listings(
            self.pool, guild_id=100)
        self.assertIn("cars", stuck)
        orphans = await ops_service.orphan_report(
            self.pool, stored_keys=["vehicles/100/x/car.png",
                                    "orphan/key.png"])
        self.assertIn("orphan/key.png", orphans["orphan_objects"])


if __name__ == "__main__":
    unittest.main()
