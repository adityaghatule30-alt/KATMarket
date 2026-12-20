"""V21 catalogue image tests."""

import os
import unittest
import uuid

import asyncpg

from kat_market.services import catalogue

TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")
G = 970001
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.7 fake"


class ValidateTests(unittest.TestCase):
    def test_valid_png(self):
        mime, ext = catalogue.validate_image(
            filename="car.png", content_type="image/png", data=PNG)
        self.assertEqual((mime, ext), ("image/png", ".png"))

    def test_rejects_pdf_exe_empty_oversized_mismatch(self):
        for kwargs in (
                dict(filename="x.pdf", content_type="application/pdf",
                     data=PDF),
                dict(filename="x.exe",
                     content_type="application/octet-stream",
                     data=b"MZ123"),
                dict(filename="x.png", content_type="image/png",
                     data=b""),
                dict(filename="x.png", content_type="image/png",
                     data=PNG + b"\x00" * catalogue.MAX_IMAGE_BYTES),
                dict(filename="x.jpg", content_type="image/png",
                     data=PNG),
                dict(filename="x.png", content_type="image/png",
                     data=b"not an image")):
            with self.assertRaises(ValueError):
                catalogue.validate_image(**kwargs)


@unittest.skipUnless(TEST_DATABASE_URL, "KAT_TEST_DATABASE_URL not set")
class CatalogueImageDbTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = await asyncpg.create_pool(
            TEST_DATABASE_URL, min_size=1, max_size=4)
        self.uploaded = {}
        self.deleted = []

    async def asyncTearDown(self):
        await self.pool.close()

    async def fake_upload(self, key, data, mime):
        self.uploaded[key] = (data, mime)

    async def fake_delete(self, key):
        self.deleted.append(key)
        self.uploaded.pop(key, None)

    async def test_upload_replace_and_cleanup(self):
        entry, _ = await catalogue.get_or_create_catalogue(
            self.pool, guild_id=G,
            name=f"Test Car {uuid.uuid4().hex[:8]}",
            state_price=1000, actor_discord_id=1)
        self.assertIsNone(entry.get("reference_image_key"))
        updated = await catalogue.set_reference_image(
            self.pool, catalogue_id=entry["id"], guild_id=G,
            filename="car.png", content_type="image/png", data=PNG,
            actor_discord_id=1, upload=self.fake_upload,
            delete=self.fake_delete, bucket="kat-market-media")
        key = f"catalogue/vehicles/{entry['id']}/reference-image.png"
        self.assertEqual(updated["reference_image_key"], key)
        self.assertIn(key, self.uploaded)
        # Replace with jpeg -> history preserved.
        jpeg = b"\xff\xd8\xff" + b"\x00" * 32
        updated = await catalogue.set_reference_image(
            self.pool, catalogue_id=entry["id"], guild_id=G,
            filename="car.jpg", content_type="image/jpeg",
            data=jpeg, actor_discord_id=1,
            upload=self.fake_upload, delete=self.fake_delete,
            bucket="kat-market-media")
        self.assertTrue(
            updated["reference_image_key"].endswith(".jpg"))
        async with self.pool.acquire() as conn:
            history = await conn.fetchval(
                "SELECT COUNT(*) FROM catalogue_image_history "
                "WHERE catalogue_id=$1", entry["id"])
        self.assertEqual(history, 1)
        # Search shows image key; wrong guild cannot replace.
        rows = await catalogue.search_catalogue(
            self.pool, guild_id=G, query=entry["name"])
        self.assertTrue(rows[0]["reference_image_key"])
        with self.assertRaises(ValueError):
            await catalogue.set_reference_image(
                self.pool, catalogue_id=entry["id"], guild_id=G + 1,
                filename="car.png", content_type="image/png",
                data=PNG, actor_discord_id=1,
                upload=self.fake_upload, delete=self.fake_delete,
                bucket="kat-market-media")
        self.assertTrue(self.deleted)  # cleanup on DB failure


if __name__ == "__main__":
    unittest.main()
