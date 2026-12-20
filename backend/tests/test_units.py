"""Tests for comparison.units."""

from __future__ import annotations

import unittest

from comparison.units import SUPPORTED_UNITS, UnitError, convert, is_supported_unit


class TestIsSupportedUnit(unittest.TestCase):
    def test_known_units_supported(self):
        for unit in ("m", "mm", "cm", "in", "ft", "meter", "inches"):
            self.assertTrue(is_supported_unit(unit))

    def test_unknown_unit_not_supported(self):
        self.assertFalse(is_supported_unit("furlong"))
        self.assertFalse(is_supported_unit(""))
        self.assertFalse(is_supported_unit(None))

    def test_supported_units_tuple_matches_is_supported(self):
        for unit in SUPPORTED_UNITS:
            self.assertTrue(is_supported_unit(unit))


class TestConvert(unittest.TestCase):
    def test_identity_conversion(self):
        self.assertAlmostEqual(convert(5.0, "m", "m"), 5.0)

    def test_m_to_mm(self):
        self.assertAlmostEqual(convert(1.0, "m", "mm"), 1000.0)

    def test_mm_to_m(self):
        self.assertAlmostEqual(convert(1000.0, "mm", "m"), 1.0)

    def test_m_to_cm(self):
        self.assertAlmostEqual(convert(1.0, "m", "cm"), 100.0)

    def test_in_to_mm_exact_definition(self):
        # 1 inch = 25.4 mm exactly, by definition.
        self.assertAlmostEqual(convert(1.0, "in", "mm"), 25.4)

    def test_ft_to_in(self):
        self.assertAlmostEqual(convert(1.0, "ft", "in"), 12.0)

    def test_round_trip(self):
        value = 3.14159
        converted = convert(value, "m", "ft")
        back = convert(converted, "ft", "m")
        self.assertAlmostEqual(back, value, places=9)

    def test_unknown_from_unit_raises(self):
        with self.assertRaises(UnitError):
            convert(1.0, "furlong", "m")

    def test_unknown_to_unit_raises(self):
        with self.assertRaises(UnitError):
            convert(1.0, "m", "furlong")

    def test_zero_value(self):
        self.assertEqual(convert(0.0, "m", "mm"), 0.0)


if __name__ == "__main__":
    unittest.main()
