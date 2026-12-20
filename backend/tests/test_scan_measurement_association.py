"""Tests for comparison.scan_measurement_association."""

from __future__ import annotations

import unittest

from comparison.scan_measurement_association import (
    UNVERIFIED_SCAN_UNITS,
    ScanMeasurementAssociationError,
    association_from_dict,
    new_scan_measurement_association,
)


class TestNewAssociation(unittest.TestCase):
    def test_valid_unverified_construction(self):
        a = new_scan_measurement_association(
            association_id="assoc-1",
            design_dimension_id="dim-1",
            scan_id="scan-1",
            scan_distance=1.1905,
            human_confirmed=True,
        )
        self.assertEqual(a.scan_coordinate_units, UNVERIFIED_SCAN_UNITS)
        self.assertFalse(a.is_scale_verified)
        self.assertIsNone(a.verified_distance())

    def test_empty_association_id_rejected(self):
        with self.assertRaises(ScanMeasurementAssociationError):
            new_scan_measurement_association("", "dim-1", "scan-1", 1.0, True)

    def test_negative_scan_distance_rejected(self):
        with self.assertRaises(ScanMeasurementAssociationError):
            new_scan_measurement_association("assoc-1", "dim-1", "scan-1", -1.0, True)

    def test_non_numeric_scan_distance_rejected(self):
        with self.assertRaises(ScanMeasurementAssociationError):
            new_scan_measurement_association("assoc-1", "dim-1", "scan-1", "far", True)

    def test_non_bool_human_confirmed_rejected(self):
        with self.assertRaises(ScanMeasurementAssociationError):
            new_scan_measurement_association("assoc-1", "dim-1", "scan-1", 1.0, "yes")

    def test_verified_unit_without_scale_rejected(self):
        with self.assertRaises(ScanMeasurementAssociationError):
            new_scan_measurement_association(
                "assoc-1", "dim-1", "scan-1", 1.0, True, verified_unit="m"
            )

    def test_unknown_verified_unit_rejected(self):
        with self.assertRaises(ScanMeasurementAssociationError):
            new_scan_measurement_association(
                "assoc-1", "dim-1", "scan-1", 1.0, True, verified_unit="furlong", verified_scale_to_unit=0.01
            )

    def test_negative_scale_rejected(self):
        with self.assertRaises(ScanMeasurementAssociationError):
            new_scan_measurement_association(
                "assoc-1", "dim-1", "scan-1", 1.0, True, verified_unit="m", verified_scale_to_unit=-0.01
            )

    def test_negative_uncertainty_rejected(self):
        with self.assertRaises(ScanMeasurementAssociationError):
            new_scan_measurement_association(
                "assoc-1",
                "dim-1",
                "scan-1",
                1.0,
                True,
                verified_unit="m",
                verified_scale_to_unit=0.01,
                measurement_uncertainty=-0.001,
            )

    def test_unknown_scan_coordinate_units_rejected(self):
        with self.assertRaises(ScanMeasurementAssociationError):
            new_scan_measurement_association(
                "assoc-1", "dim-1", "scan-1", 1.0, True, scan_coordinate_units="furlong"
            )

    def test_verified_via_explicit_scale(self):
        a = new_scan_measurement_association(
            "assoc-1",
            "dim-1",
            "scan-1",
            119.05,
            True,
            verified_unit="m",
            verified_scale_to_unit=0.01,
        )
        self.assertTrue(a.is_scale_verified)
        self.assertAlmostEqual(a.verified_distance(), 1.1905)

    def test_verified_via_named_scan_units_no_separate_scale(self):
        a = new_scan_measurement_association(
            "assoc-1", "dim-1", "scan-1", 2.5, True, scan_coordinate_units="m"
        )
        self.assertTrue(a.is_scale_verified)
        self.assertEqual(a.verified_distance(), 2.5)

    def test_metadata_copied_not_aliased(self):
        metadata = {"k": "v"}
        a = new_scan_measurement_association(
            "assoc-1", "dim-1", "scan-1", 1.0, True, metadata=metadata
        )
        metadata["k"] = "changed"
        self.assertEqual(a.metadata["k"], "v")

    def test_to_dict_round_trip_fields(self):
        a = new_scan_measurement_association(
            "assoc-1",
            "dim-1",
            "scan-1",
            1.0,
            True,
            project_reference="proj-1",
            verified_unit="m",
            verified_scale_to_unit=0.01,
            measurement_uncertainty=0.002,
        )
        payload = a.to_dict()
        self.assertEqual(payload["association_id"], "assoc-1")
        self.assertEqual(payload["verified_unit"], "m")
        self.assertEqual(payload["verified_scale_to_unit"], 0.01)
        self.assertEqual(payload["measurement_uncertainty"], 0.002)


class TestAssociationFromDict(unittest.TestCase):
    def test_valid_dict(self):
        a = association_from_dict(
            {
                "association_id": "assoc-1",
                "design_dimension_id": "dim-1",
                "scan_id": "scan-1",
                "scan_distance": 1.5,
                "human_confirmed": True,
            }
        )
        self.assertEqual(a.scan_distance, 1.5)
        self.assertTrue(a.human_confirmed)

    def test_missing_required_field_raises_readable_error(self):
        with self.assertRaises(ScanMeasurementAssociationError) as ctx:
            association_from_dict({"association_id": "assoc-1", "design_dimension_id": "dim-1"})
        self.assertIn("missing required field", str(ctx.exception))

    def test_non_dict_payload_rejected(self):
        with self.assertRaises(ScanMeasurementAssociationError):
            association_from_dict("not a dict")

    def test_human_confirmed_defaults_false_when_absent(self):
        a = association_from_dict(
            {
                "association_id": "assoc-1",
                "design_dimension_id": "dim-1",
                "scan_id": "scan-1",
                "scan_distance": 1.0,
            }
        )
        self.assertFalse(a.human_confirmed)


if __name__ == "__main__":
    unittest.main()
