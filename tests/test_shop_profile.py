"""V17 shop/profile tests (disposable PG)."""

import asyncio
import os
import unittest
import uuid

import asyncpg

from kat_market import ui
from kat_market.services import economy, profile, shop

TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")
G, G2 = 930001, 930002
USER = int(uuid.uuid4().int % 10**12) + 1000


@unittest.skipUnless(TEST_DATABASE_URL, "KAT_TEST_DATABASE_URL not set")
class ShopProfileTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = await asyncpg.create_pool(
            TEST_DATABASE_URL, min_size=1, max_size=6)
        await economy.credit(
            self.pool, guild_id=G, user_discord_id=USER,
            amount=100000, entry_type="ADMIN_GRANT",
            idempotency_key=f"seed:{uuid.uuid4().hex}")

    async def asyncTearDown(self):
        await self.pool.close()

    async def test_starter_catalogue_seeded_and_lookup(self):
        products = await shop.list_products(self.pool, guild_id=G)
        keys = {p["product_key"] for p in products}
        for expected in ("violet_theme", "neon_theme",
                         "royal_banner", "gold_frame",
                         "highlight_token", "seasonal_badge"):
            self.assertIn(expected, keys)
        by_key = await shop.get_product(
            self.pool, guild_id=G, identifier="violet_theme")
        by_id = await shop.get_product(
            self.pool, guild_id=G, identifier=by_key["id"])
        self.assertEqual(by_key["id"], by_id["id"])
        # Global products visible in another guild too.
        other = await shop.list_products(self.pool, guild_id=G2)
        self.assertTrue(other)

    async def test_buy_receipt_and_duplicate_permanent(self):
        result = await shop.buy(
            self.pool, guild_id=G, user_discord_id=USER,
            identifier="neon_theme",
            idempotency_key=f"t:{uuid.uuid4().hex}")
        self.assertTrue(
            result["transaction_id"].startswith("KAT-COIN-"))
        with self.assertRaises(ValueError):
            await shop.buy(
                self.pool, guild_id=G, user_discord_id=USER,
                identifier="neon_theme",
                idempotency_key=f"t:{uuid.uuid4().hex}")

    async def test_insufficient_and_missing_helpful(self):
        poor = 6666
        with self.assertRaises(ValueError):
            await shop.buy(
                self.pool, guild_id=G, user_discord_id=poor,
                identifier="gold_frame",
                idempotency_key=f"t:{uuid.uuid4().hex}")
        with self.assertRaises(ValueError) as ctx:
            await shop.buy(
                self.pool, guild_id=G, user_discord_id=USER,
                identifier="does_not_exist",
                idempotency_key=f"t:{uuid.uuid4().hex}")
        self.assertIn("Available:", str(ctx.exception))

    async def test_concurrent_and_idempotent(self):
        key = f"t:{uuid.uuid4().hex}"
        results = await asyncio.gather(
            shop.buy(self.pool, guild_id=G, user_discord_id=USER,
                     identifier="refresh_token",
                     idempotency_key=key),
            shop.buy(self.pool, guild_id=G, user_discord_id=USER,
                     identifier="refresh_token",
                     idempotency_key=key),
            return_exceptions=True)
        ok = [r for r in results if isinstance(r, dict)]
        self.assertTrue(ok)
        async with self.pool.acquire() as conn:
            count = await conn.fetchval(
                "SELECT COUNT(*) FROM shop_purchases "
                "WHERE guild_id=$1 AND idempotency_key=$2",
                str(G), key)
        self.assertEqual(count, 1)

    async def test_stock_and_inactive(self):
        item = await shop.admin_upsert_product(
            self.pool, guild_id=G, product_key="test_limited",
            name="Limited", price_coins=10, category="COLLECTIBLES",
            status="ACTIVE", stock=1)
        await shop.buy(self.pool, guild_id=G, user_discord_id=USER,
                       identifier="test_limited",
                       idempotency_key=f"t:{uuid.uuid4().hex}")
        with self.assertRaises(ValueError):
            await shop.buy(
                self.pool, guild_id=G, user_discord_id=USER + 1,
                identifier="test_limited",
                idempotency_key=f"t:{uuid.uuid4().hex}")
        await shop.admin_upsert_product(
            self.pool, guild_id=G, product_key="test_limited",
            name="Limited", price_coins=10, category="COLLECTIBLES",
            status="DISABLED", stock=5)
        with self.assertRaises(ValueError):
            await shop.buy(
                self.pool, guild_id=G, user_discord_id=USER,
                identifier="test_limited",
                idempotency_key=f"t:{uuid.uuid4().hex}")

    async def test_inventory_equip_use_refund(self):
        result = await shop.buy(
            self.pool, guild_id=G, user_discord_id=USER,
            identifier="royal_banner",
            idempotency_key=f"t:{uuid.uuid4().hex}")
        items = await shop.inventory(
            self.pool, guild_id=G, user_discord_id=USER)
        banner = [i for i in items
                  if i["product_key"] == "royal_banner"][0]
        await shop.equip(self.pool, guild_id=G,
                         user_discord_id=USER,
                         inventory_id=banner["id"])
        data = await profile.profile_data(
            self.pool, guild_id=G, user_discord_id=USER)
        self.assertEqual(data["custom"]["banner_key"],
                         "royal_banner")
        # Refund creates compensating entry.
        before = (await economy.get_wallet(
            self.pool, guild_id=G,
            user_discord_id=USER))["balance"]
        await shop.refund(
            self.pool, guild_id=G,
            purchase_id=result["purchase"]["id"],
            actor_discord_id=1)
        after = (await economy.get_wallet(
            self.pool, guild_id=G,
            user_discord_id=USER))["balance"]
        self.assertEqual(after - before, 500)

    async def test_profile_stats_and_privacy_customisation(self):
        await profile.update_customisation(
            self.pool, guild_id=G, user_discord_id=USER,
            about_me="Trader", theme="neon", is_public=False)
        data = await profile.profile_data(
            self.pool, guild_id=G, user_discord_id=USER)
        self.assertEqual(data["custom"]["about_me"], "Trader")
        self.assertFalse(data["custom"]["is_public"])
        self.assertIn("verified_sales", data["stats"])
        with self.assertRaises(ValueError):
            await profile.update_customisation(
                self.pool, guild_id=G, user_discord_id=USER,
                theme="invalid_theme")

    def test_ui_builders(self):
        level, bar, _ = ui.xp_bar(450)
        self.assertGreaterEqual(level, 3)
        self.assertEqual(len(bar), 12)
        page, idx, pages = ui.paginate(list(range(20)), 1, 8)
        self.assertEqual((len(page), idx, pages), (8, 1, 3))
        self.assertIn("KAT Coins", ui.coins(1250))


if __name__ == "__main__":
    unittest.main()
