"""Tests for measurements.distance_measurement.

All exact-value assertions use synthetic MeasurementPoints (no RANSAC/
sampling randomness is involved in this module at all). A separate
opt-in suite at the bottom runs against the real processed point cloud
from Virgin 2 (scans/processed/barracks_cloud.ply), structural checks
only.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from measurements.distance_measurement import (  # noqa: E402
    DistanceMeasurementError,
    measure_point_to_point,
)
from measurements.measurement_point import (  # noqa: E402
    MeasurementPoint,
    EndpointProvenance,
    point_from_coordinate,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REAL_PROCESSED_CLOUD_PATH = PROJECT_ROOT / "scans" / "processed" / "barracks_cloud.ply"


def _pt(coordinate, label="synthetic"):
    return point_from_coordinate(coordinate, label)


class TestMeasurePointToPoint(unittest.TestCase):
    def test_axis_aligned_distance(self):
        a = _pt((0.0, 0.0, 0.0))
        b = _pt((3.0, 0.0, 0.0))
        result = measure_point_to_point(a, b)
        self.assertAlmostEqual(result.distance, 3.0)
        self.assertEqual(result.delta, (3.0, 0.0, 0.0))
        self.assertEqual(result.midpoint, (1.5, 0.0, 0.0))

    def test_three_four_five_triangle(self):
        a = _pt((0.0, 0.0, 0.0))
        b = _pt((3.0, 4.0, 0.0))
        result = measure_point_to_point(a, b)
        self.assertAlmostEqual(result.distance, 5.0)

    def test_three_dimensional_pythagorean(self):
        a = _pt((0.0, 0.0, 0.0))
        b = _pt((2.0, 3.0, 6.0))  # 2^2+3^2+6^2 = 49 -> distance 7
        result = measure_point_to_point(a, b)
        self.assertAlmostEqual(result.distance, 7.0)

    def test_zero_distance_same_coordinate(self):
        a = _pt((5.0, 5.0, 5.0))
        b = _pt((5.0, 5.0, 5.0))
        result = measure_point_to_point(a, b)
        self.assertEqual(result.distance, 0.0)
        self.assertEqual(result.delta, (0.0, 0.0, 0.0))

    def test_zero_distance_same_object(self):
        a = _pt((1.0, 2.0, 3.0))
        result = measure_point_to_point(a, a)
        self.assertEqual(result.distance, 0.0)

    def test_sign_change_coordinates(self):
        a = _pt((-1.0, -1.0, -1.0))
        b = _pt((1.0, 1.0, 1.0))
        result = measure_point_to_point(a, b)
        self.assertAlmostEqual(result.distance, np.sqrt(12.0))
        self.assertEqual(result.delta, (2.0, 2.0, 2.0))

    def test_large_coordinate_values(self):
        a = _pt((0.0, 0.0, 0.0))
        b = _pt((1e9, 0.0, 0.0))
        result = measure_point_to_point(a, b)
        self.assertAlmostEqual(result.distance, 1e9)

    def test_symmetry_distance_equal(self):
        a = _pt((1.0, 2.0, 3.0))
        b = _pt((4.0, -5.0, 6.0))
        forward = measure_point_to_point(a, b)
        backward = measure_point_to_point(b, a)
        self.assertAlmostEqual(forward.distance, backward.distance)

    def test_symmetry_delta_negated(self):
        a = _pt((1.0, 2.0, 3.0))
        b = _pt((4.0, -5.0, 6.0))
        forward = measure_point_to_point(a, b)
        backward = measure_point_to_point(b, a)
        for fd, bd in zip(forward.delta, backward.delta):
            self.assertAlmostEqual(fd, -bd)

    def test_midpoint_correctness(self):
        a = _pt((0.0, 0.0, 0.0))
        b = _pt((10.0, -10.0, 20.0))
        result = measure_point_to_point(a, b)
        self.assertEqual(result.midpoint, (5.0, -5.0, 10.0))

    def test_coordinate_units_always_unverified(self):
        a = _pt((0.0, 0.0, 0.0))
        b = _pt((1.0, 1.0, 1.0))
        result = measure_point_to_point(a, b)
        self.assertEqual(result.coordinate_units, "unverified")

    def test_result_carries_original_endpoints(self):
        a = _pt((1.0, 1.0, 1.0))
        b = _pt((2.0, 2.0, 2.0))
        result = measure_point_to_point(a, b)
        self.assertIs(result.point_a, a)
        self.assertIs(result.point_b, b)

    def test_distance_is_never_negative(self):
        a = _pt((-100.0, -100.0, -100.0))
        b = _pt((100.0, 100.0, 100.0))
        result = measure_point_to_point(a, b)
        self.assertGreaterEqual(result.distance, 0.0)

    def test_does_not_mutate_endpoints(self):
        a = _pt((1.0, 2.0, 3.0))
        b = _pt((4.0, 5.0, 6.0))
        coord_a_before = a.coordinate
        coord_b_before = b.coordinate
        measure_point_to_point(a, b)
        self.assertEqual(a.coordinate, coord_a_before)
        self.assertEqual(b.coordinate, coord_b_before)

    def test_wrong_type_point_a_raises(self):
        b = _pt((1.0, 1.0, 1.0))
        with self.assertRaises(DistanceMeasurementError):
            measure_point_to_point((1.0, 2.0, 3.0), b)

    def test_wrong_type_point_b_raises(self):
        a = _pt((1.0, 1.0, 1.0))
        with self.assertRaises(DistanceMeasurementError):
            measure_point_to_point(a, "not a point")

    def test_manually_constructed_non_finite_point_raises(self):
        a = MeasurementPoint(
            coordinate=(float("nan"), 0.0, 0.0),
            provenance=EndpointProvenance.USER_COORDINATE,
            source_label="bad",
        )
        b = _pt((1.0, 1.0, 1.0))
        with self.assertRaises(DistanceMeasurementError):
            measure_point_to_point(a, b)

    def test_manually_constructed_wrong_dimension_raises(self):
        a = MeasurementPoint(
            coordinate=(1.0, 2.0),  # type: ignore[arg-type]
            provenance=EndpointProvenance.USER_COORDINATE,
            source_label="bad",
        )
        b = _pt((1.0, 1.0, 1.0))
        with self.assertRaises(DistanceMeasurementError):
            measure_point_to_point(a, b)


@unittest.skipUnless(
    REAL_PROCESSED_CLOUD_PATH.exists(),
    "Real processed point cloud not present locally; skipping real-data integration test.",
)
class TestRealProcessedCloud(unittest.TestCase):
    def test_measure_two_real_points(self):
        cloud = o3d.io.read_point_cloud(str(REAL_PROCESSED_CLOUD_PATH))
        points = np.asarray(cloud.points)
        a = point_from_coordinate(tuple(points[0]), str(REAL_PROCESSED_CLOUD_PATH))
        b = point_from_coordinate(tuple(points[-1]), str(REAL_PROCESSED_CLOUD_PATH))
        result = measure_point_to_point(a, b)
        self.assertGreaterEqual(result.distance, 0.0)
        self.assertTrue(np.isfinite(result.distance))


if __name__ == "__main__":
    unittest.main()
