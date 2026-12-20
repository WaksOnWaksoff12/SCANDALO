"""Tests for comparison.design_dimension."""

from __future__ import annotations

import unittest

from comparison.design_dimension import (
    DesignDimensionError,
    design_dimension_from_dict,
    new_design_dimension,
)


class TestNewDesignDimension(unittest.TestCase):
    def test_valid_construction(self):
        d = new_design_dimension(
            dimension_id="dim-1",
            value=3.0,
            unit="m",
            component_reference="wall-A",
            source_drawing="A-101.pdf",
            project_reference="proj-1",
            source_page_or_sheet="A-101",
            human_verified=True,
        )
        self.assertEqual(d.dimension_id, "dim-1")
        self.assertEqual(d.value, 3.0)
        self.assertEqual(d.unit, "m")
        self.assertTrue(d.human_verified)

    def test_defaults(self):
        d = new_design_dimension("dim-1", 1.0, "m", "wall-A", "A-101.pdf")
        self.assertIsNone(d.project_reference)
        self.assertIsNone(d.source_page_or_sheet)
        self.assertFalse(d.human_verified)
        self.assertEqual(d.metadata, {})

    def test_empty_dimension_id_rejected(self):
        with self.assertRaises(DesignDimensionError):
            new_design_dimension("", 1.0, "m", "wall-A", "A-101.pdf")

    def test_empty_component_reference_rejected(self):
        with self.assertRaises(DesignDimensionError):
            new_design_dimension("dim-1", 1.0, "m", "", "A-101.pdf")

    def test_empty_source_drawing_rejected(self):
        with self.assertRaises(DesignDimensionError):
            new_design_dimension("dim-1", 1.0, "m", "wall-A", "")

    def test_non_numeric_value_rejected(self):
        with self.assertRaises(DesignDimensionError):
            new_design_dimension("dim-1", "three", "m", "wall-A", "A-101.pdf")

    def test_bool_value_rejected(self):
        with self.assertRaises(DesignDimensionError):
            new_design_dimension("dim-1", True, "m", "wall-A", "A-101.pdf")

    def test_negative_value_rejected(self):
        with self.assertRaises(DesignDimensionError):
            new_design_dimension("dim-1", -1.0, "m", "wall-A", "A-101.pdf")

    def test_zero_value_allowed(self):
        d = new_design_dimension("dim-1", 0.0, "m", "wall-A", "A-101.pdf")
        self.assertEqual(d.value, 0.0)

    def test_unknown_unit_rejected(self):
        with self.assertRaises(DesignDimensionError):
            new_design_dimension("dim-1", 1.0, "furlong", "wall-A", "A-101.pdf")

    def test_non_bool_human_verified_rejected(self):
        with self.assertRaises(DesignDimensionError):
            new_design_dimension("dim-1", 1.0, "m", "wall-A", "A-101.pdf", human_verified="yes")

    def test_metadata_is_copied_not_aliased(self):
        metadata = {"k": "v"}
        d = new_design_dimension("dim-1", 1.0, "m", "wall-A", "A-101.pdf", metadata=metadata)
        metadata["k"] = "changed"
        self.assertEqual(d.metadata["k"], "v")

    def test_to_dict_round_trip_fields(self):
        d = new_design_dimension(
            "dim-1", 1.0, "m", "wall-A", "A-101.pdf", project_reference="proj-1", human_verified=True
        )
        payload = d.to_dict()
        self.assertEqual(payload["dimension_id"], "dim-1")
        self.assertEqual(payload["value"], 1.0)
        self.assertEqual(payload["unit"], "m")
        self.assertEqual(payload["project_reference"], "proj-1")
        self.assertTrue(payload["human_verified"])


class TestDesignDimensionFromDict(unittest.TestCase):
    def test_valid_dict(self):
        d = design_dimension_from_dict(
            {
                "dimension_id": "dim-1",
                "value": 2.5,
                "unit": "mm",
                "component_reference": "wall-A",
                "source_drawing": "A-101.pdf",
            }
        )
        self.assertEqual(d.value, 2.5)
        self.assertEqual(d.unit, "mm")

    def test_missing_required_field_raises_readable_error(self):
        with self.assertRaises(DesignDimensionError) as ctx:
            design_dimension_from_dict({"dimension_id": "dim-1", "value": 1.0, "unit": "m"})
        self.assertIn("missing required field", str(ctx.exception))

    def test_non_dict_payload_rejected(self):
        with self.assertRaises(DesignDimensionError):
            design_dimension_from_dict(["not", "a", "dict"])

    def test_bad_unit_in_dict_raises(self):
        with self.assertRaises(DesignDimensionError):
            design_dimension_from_dict(
                {
                    "dimension_id": "dim-1",
                    "value": 1.0,
                    "unit": "furlong",
                    "component_reference": "wall-A",
                    "source_drawing": "A-101.pdf",
                }
            )

    def test_human_verified_defaults_false_when_absent(self):
        d = design_dimension_from_dict(
            {
                "dimension_id": "dim-1",
                "value": 1.0,
                "unit": "m",
                "component_reference": "wall-A",
                "source_drawing": "A-101.pdf",
            }
        )
        self.assertFalse(d.human_verified)


if __name__ == "__main__":
    unittest.main()
