"""V27 security center tests."""

import os
import unittest
import uuid

import asyncpg

from kat_market.services import security_center

TEST_DATABASE_URL = os.getenv("KAT_TEST_DATABASE_URL")


@unittest.skipUnless(TEST_DATABASE_URL, "KAT_TEST_DATABASE_URL not set")
class SecurityCenterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = await asyncpg.create_pool(
            TEST_DATABASE_URL, min_size=1, max_size=4)
        self.key = f"test:{uuid.uuid4()}"

    async def asyncTearDown(self):
        await self.pool.close()

    async def test_alert_dedupe_and_dashboard(self):
        first = await security_center.raise_alert(
            self.pool, alert_type="REPEATED_SUBMISSIONS",
            origin_guild_id=970001, details="x",
            dedupe_key=self.key)
        second = await security_center.raise_alert(
            self.pool, alert_type="REPEATED_SUBMISSIONS",
            origin_guild_id=970001, details="y",
            dedupe_key=self.key)
        self.assertEqual(first["id"], second["id"])
        counts = await security_center.dashboard_counts(self.pool)
        self.assertGreaterEqual(counts["open_alerts"], 1)

    async def test_notes_and_audit(self):
        note = await security_center.add_case_note(
            self.pool, report_id=1, author_discord_id=111,
            note="Internal only")
        self.assertEqual(note["note"], "Internal only")
        await security_center.audit(
            self.pool, actor_discord_id=111, guild_id=970001,
            action="CASE_TRANSITION", target_type="CASE",
            target_id=1, old_state="REPORTED",
            new_state="UNDER_INVESTIGATION")
        with self.assertRaises(ValueError):
            await security_center.add_case_note(
                self.pool, report_id=1, author_discord_id=111,
                note="  ")


if __name__ == "__main__":
    unittest.main()
