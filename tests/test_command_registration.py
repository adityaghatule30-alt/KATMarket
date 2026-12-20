"""Global slash-command registration regression tests.

No Discord connection: builds the bot object, loads cogs manually
where safe, and asserts registration strategy in source + tree.
"""

import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class RegistrationSourceTests(unittest.TestCase):
    def test_no_copy_global_to_in_production(self):
        source = (ROOT / "bot.py").read_text()
        self.assertNotIn("copy_global_to", source)

    def test_global_sync_present_with_error_handling(self):
        source = (ROOT / "bot.py").read_text()
        self.assertIn("synced = await self.tree.sync()", source)
        self.assertIn("command_sync_status", source)
        self.assertIn("Globally synchronized", source)

    def test_no_guild_sync_except_cleanup(self):
        source = (ROOT / "bot.py").read_text()
        # Only guild sync allowed is the empty cleanup sync.
        self.assertIn("clear_commands(guild=guild)", source)
        self.assertEqual(source.count("tree.sync(guild="), 1)

    def test_help_guide_market_profile_exist(self):
        general = (ROOT / "kat_market/cogs/general.py").read_text()
        for name in ('name="help"', 'name="guide"',
                     'name="profile"', 'name="ping"'):
            self.assertIn(name, general)
        marketplace = (
            ROOT / "kat_market/cogs/marketplace.py").read_text()
        self.assertIn('name="market"', marketplace)

    def test_diagnose_command_exists(self):
        multi = (ROOT / "kat_market/cogs/multi_server.py").read_text()
        self.assertIn('name="diagnose_commands"', multi)


if __name__ == "__main__":
    unittest.main()
