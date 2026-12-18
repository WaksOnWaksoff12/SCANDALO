"""Tests for measurements.measurement_quality.

Synthetic MeasurementPoints/PointToPointMeasurements/PlaneCorrespondences
for all assertions -- this module does no file or Open3D I/O itself.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from measurements.distance_measurement import measure_point_to_point  # noqa: E402
from measurements.measurement_point import point_from_coordinate  # noqa: E402
from measurements.measurement_quality import (  # noqa: E402
    MeasurementQualityError,
    build_measurement_quality_report,
    measurement_quality_report_to_dict,
)
from measurements.plane_snapping import PlaneCorrespondence  # noqa: E402


def _correspondence(plane_index=0, rms=0.004, max_abs=0.01, fraction=0.2, classification="wall_candidate",
                     footprint_diagonal=10.0):
    return PlaneCorrespondence(
        plane_index=plane_index,
        derived_centroid=(0.0, 0.0, 5.0),
        derived_normal=(0.0, 0.0, 1.0),
        angle_to_reported_normal_deg=1.2,
        plane_cloud_point_count=500,
        plane_footprint_diagonal=footprint_diagonal,
        reported_rms_residual=rms,
        reported_max_abs_residual=max_abs,
        reported_inlier_fraction_of_original=fraction,
        reported_classification=classification,
    )


class TestBuildMeasurementQualityReportUnsnapped(unittest.TestCase):
    def setUp(self):
        self.a = point_from_coordinate((0.0, 0.0, 0.0), "cloud_a")
        self.b = point_from_coordinate((3.0, 4.0, 0.0), "cloud_a")
        self.measurement = measure_point_to_point(self.a, self.b)

    def test_basic_report_shape(self):
        report = build_measurement_quality_report(self.measurement)
        self.assertEqual(report.distance, 5.0)
        self.assertEqual(report.coordinate_units, "unverified")
        self.assertEqual(report.endpoint_a.source_label, "cloud_a")
        self.assertEqual(report.endpoint_b.source_label, "cloud_a")
        self.assertIsNone(report.endpoint_a.plane_fit_rms_residual)
        self.assertIsNone(report.endpoint_a.snap_mode)

    def test_standing_notes_present_and_nonempty(self):
        report = build_measurement_quality_report(self.measurement)
        self.assertTrue(report.sampling_limitation_note)
        self.assertTrue(report.coordinate_units_note)
        self.assertTrue(report.accuracy_validation_note)
        self.assertTrue(report.plane_fit_quality_only_note)

    def test_no_accuracy_claim_language(self):
        report = build_measurement_quality_report(self.measurement)
        lowered = report.accuracy_validation_note.lower()
        self.assertIn("not", lowered)
        self.assertNotIn("accurate to", lowered)

    def test_same_source_label_no_mismatch_warning(self):
        report = build_measurement_quality_report(self.measurement)
        self.assertFalse(any("different sources" in w for w in report.warnings))

    def test_different_source_labels_warns(self):
        a = point_from_coordinate((0.0, 0.0, 0.0), "cloud_a")
        b = point_from_coordinate((1.0, 0.0, 0.0), "cloud_b")
        measurement = measure_point_to_point(a, b)
        report = build_measurement_quality_report(measurement)
        self.assertTrue(any("different sources" in w for w in report.warnings))

    def test_zero_distance_warns(self):
        a = point_from_coordinate((1.0, 1.0, 1.0), "cloud_a")
        b = point_from_coordinate((1.0, 1.0, 1.0), "cloud_a")
        measurement = measure_point_to_point(a, b)
        report = build_measurement_quality_report(measurement)
        self.assertTrue(any("exactly zero" in w for w in report.warnings))

    def test_off_surface_user_coordinate_warns(self):
        reference = point_from_coordinate  # just reuse helper namespace
        import open3d as o3d
        import numpy as np

        cloud = o3d.geometry.PointCloud()
        cloud.points = o3d.utility.Vector3dVector(np.array([[0.0, 0.0, 0.0]]))
        a = point_from_coordinate((5.0, 0.0, 0.0), "off_surface_pick", reference_cloud=cloud)
        b = point_from_coordinate((0.0, 0.0, 0.0), "off_surface_pick", reference_cloud=cloud)
        measurement = measure_point_to_point(a, b)
        report = build_measurement_quality_report(measurement)
        self.assertTrue(any("may not lie on the scanned surface" in w for w in report.warnings))

    def test_wrong_type_measurement_raises(self):
        with self.assertRaises(MeasurementQualityError):
            build_measurement_quality_report("not a measurement")


class TestBuildMeasurementQualityReportSnapped(unittest.TestCase):
    def setUp(self):
        self.a = point_from_coordinate(
            (1.0, 2.0, 5.0), "cloud_a",
        )
        # Simulate a snapped endpoint by hand (as plane_snapping.snap_to_plane would build it).
        from measurements.measurement_point import MeasurementPoint, EndpointProvenance

        self.snapped_b = MeasurementPoint(
            coordinate=(2.0, 2.0, 5.0),
            provenance=EndpointProvenance.PROJECTED_POINT,
            source_label="cloud_a",
            source_index=None,
            nearest_observed_distance=0.01,
            details={
                "snap_mode": "projected",
                "plane_index": 3,
                "source_coordinate": (2.0, 2.0, 7.0),
                "snap_displacement": 2.0,
            },
        )
        self.measurement = measure_point_to_point(self.a, self.snapped_b)
        self.correspondence = _correspondence(plane_index=3)

    def test_snapped_endpoint_carries_plane_fit_quality(self):
        report = build_measurement_quality_report(
            self.measurement, plane_correspondence_b=self.correspondence
        )
        self.assertEqual(report.endpoint_b.plane_fit_rms_residual, 0.004)
        self.assertEqual(report.endpoint_b.plane_fit_max_abs_residual, 0.01)
        self.assertEqual(report.endpoint_b.plane_fit_classification, "wall_candidate")
        self.assertEqual(report.endpoint_b.snap_displacement, 2.0)
        self.assertEqual(report.endpoint_b.plane_index, 3)
        self.assertEqual(report.endpoint_b.plane_footprint_diagonal, 10.0)

    def test_projected_point_with_good_support_does_not_warn(self):
        # nearest_observed_distance=0.01 against a footprint diagonal of
        # 10.0 is 0.1% -- well under the warning threshold.
        report = build_measurement_quality_report(
            self.measurement, plane_correspondence_b=self.correspondence
        )
        self.assertFalse(any("lacks nearby observed support" in w for w in report.warnings))

    def test_projected_point_lacking_nearby_support_warns(self):
        from measurements.measurement_point import MeasurementPoint, EndpointProvenance

        far_from_support_b = MeasurementPoint(
            coordinate=(2.0, 2.0, 5.0),
            provenance=EndpointProvenance.PROJECTED_POINT,
            source_label="cloud_a",
            source_index=None,
            nearest_observed_distance=5.0,  # 50% of footprint_diagonal=10.0
            details={
                "snap_mode": "projected",
                "plane_index": 3,
                "source_coordinate": (2.0, 2.0, 7.0),
                "snap_displacement": 2.0,
            },
        )
        measurement = measure_point_to_point(self.a, far_from_support_b)
        report = build_measurement_quality_report(
            measurement, plane_correspondence_b=self.correspondence
        )
        self.assertTrue(any("lacks nearby observed support" in w for w in report.warnings))

    def test_nearest_mode_snap_never_triggers_support_warning(self):
        # "nearest" mode always IS an observed point (nearest_observed_distance
        # is 0.0 by construction in plane_snapping.snap_to_plane), so the
        # "lacks nearby observed support" warning must never fire for it.
        from measurements.measurement_point import MeasurementPoint, EndpointProvenance

        nearest_b = MeasurementPoint(
            coordinate=(2.0, 2.0, 5.0),
            provenance=EndpointProvenance.OBSERVED_POINT,
            source_label="cloud_a",
            source_index=42,
            nearest_observed_distance=0.0,
            details={
                "snap_mode": "nearest",
                "plane_index": 3,
                "source_coordinate": (2.0, 2.0, 7.0),
                "snap_displacement": 2.0,
            },
        )
        measurement = measure_point_to_point(self.a, nearest_b)
        report = build_measurement_quality_report(
            measurement, plane_correspondence_b=self.correspondence
        )
        self.assertFalse(any("lacks nearby observed support" in w for w in report.warnings))

    def test_snapped_endpoint_with_same_source_label_does_not_warn_different_sources(self):
        # Fixed after a safety review: a snapped endpoint sharing its
        # source_label with its unsnapped partner (as cli_measure.py now
        # constructs it) must not trigger a false "different sources"
        # warning just because it was snapped.
        report = build_measurement_quality_report(
            self.measurement, plane_correspondence_b=self.correspondence
        )
        self.assertFalse(any("different sources" in w for w in report.warnings))

    def test_missing_correspondence_for_snapped_endpoint_raises(self):
        with self.assertRaises(MeasurementQualityError):
            build_measurement_quality_report(self.measurement)

    def test_correspondence_for_unsnapped_endpoint_raises(self):
        with self.assertRaises(MeasurementQualityError):
            build_measurement_quality_report(
                self.measurement, plane_correspondence_a=self.correspondence
            )

    def test_mismatched_plane_index_raises(self):
        wrong_correspondence = _correspondence(plane_index=99)
        with self.assertRaises(MeasurementQualityError):
            build_measurement_quality_report(
                self.measurement, plane_correspondence_b=wrong_correspondence
            )


class TestMeasurementQualityReportToDict(unittest.TestCase):
    def test_dict_shape(self):
        a = point_from_coordinate((0.0, 0.0, 0.0), "cloud_a")
        b = point_from_coordinate((1.0, 0.0, 0.0), "cloud_a")
        measurement = measure_point_to_point(a, b)
        report = build_measurement_quality_report(measurement)
        data = measurement_quality_report_to_dict(report)
        self.assertEqual(data["distance"], 1.0)
        self.assertEqual(data["coordinate_units"], "unverified")
        self.assertIn("endpoint_a", data)
        self.assertIn("endpoint_b", data)
        self.assertIsNone(data["endpoint_a"]["plane_fit_quality"])
        self.assertIn("notes", data)
        self.assertIn("accuracy_validation", data["notes"])

    def test_dict_includes_plane_fit_quality_when_snapped(self):
        from measurements.measurement_point import MeasurementPoint, EndpointProvenance

        a = point_from_coordinate((0.0, 0.0, 0.0), "cloud_a")
        snapped_b = MeasurementPoint(
            coordinate=(1.0, 0.0, 0.0),
            provenance=EndpointProvenance.OBSERVED_POINT,
            source_label="cloud_a",
            source_index=42,
            nearest_observed_distance=0.0,
            details={"snap_mode": "nearest", "plane_index": 1, "snap_displacement": 0.02},
        )
        measurement = measure_point_to_point(a, snapped_b)
        report = build_measurement_quality_report(
            measurement, plane_correspondence_b=_correspondence(plane_index=1)
        )
        data = measurement_quality_report_to_dict(report)
        self.assertIsNotNone(data["endpoint_b"]["plane_fit_quality"])
        self.assertEqual(data["endpoint_b"]["plane_fit_quality"]["classification"], "wall_candidate")

    def test_wrong_type_raises(self):
        with self.assertRaises(MeasurementQualityError):
            measurement_quality_report_to_dict("not a report")


if __name__ == "__main__":
    unittest.main()
