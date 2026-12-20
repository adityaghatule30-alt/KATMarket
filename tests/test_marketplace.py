"""Milestone B validation tests (service rules, no database)."""

import unittest

from kat_market.services.marketplace_listings import (
    BUSINESS_TYPES,
    OTHER_TYPES,
    validate_listing,
)


class MarketplaceValidationTests(unittest.TestCase):
    def test_all_business_types_valid(self):
        self.assertEqual(len(BUSINESS_TYPES), 10)
        for business_type in BUSINESS_TYPES:
            validate_listing(
                "BUSINESS", business_type, "Shop", 1000,
                {"location": "Downtown", "daily_revenue": 100},
            )

    def test_business_requires_location_and_revenue(self):
        with self.assertRaises(ValueError):
            validate_listing(
                "BUSINESS", "24/7 Store", "Shop", 1000, {})
        with self.assertRaises(ValueError):
            validate_listing(
                "BUSINESS", "Unknown", "Shop", 1000,
                {"location": "X", "daily_revenue": 1})

    def test_other_types_and_positive_price(self):
        self.assertEqual(
            OTHER_TYPES,
            ["Balloon", "Tag", "Skateboard", "Jetpack", "Other"],
        )
        validate_listing("OTHER", "Jetpack", "Jetpack", 500, {})
        with self.assertRaises(ValueError):
            validate_listing("OTHER", "Jetpack", "Jetpack", 0, {})
        with self.assertRaises(ValueError):
            validate_listing("SKIN", None, "Skin", -1, {})

    def test_property_type_required(self):
        validate_listing("PROPERTY", "Apartment", "Flat", 100, {})
        with self.assertRaises(ValueError):
            validate_listing("PROPERTY", "Castle", "Flat", 100, {})


if __name__ == "__main__":
    unittest.main()
