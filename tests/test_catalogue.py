"""Milestone C unit tests (normalization)."""
import unittest
from kat_market.services.catalogue import normalize_name

class CatalogueUnitTests(unittest.TestCase):
    def test_normalize_name(self):
        self.assertEqual(normalize_name("  BMW   987!! "), "bmw 987")
        self.assertEqual(normalize_name("Mercedes-Benz"), "mercedes benz")
        self.assertEqual(normalize_name(""), "")

if __name__ == "__main__":
    unittest.main()
