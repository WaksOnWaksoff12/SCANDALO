"""Tests for measurements.measurement_point.

Synthetic clouds for exact-value assertions (including zero-distance,
sign-change, and large-coordinate cases). A separate opt-in suite at the
bottom runs against the real processed point cloud from Virgin 2
(scans/processed/barracks_cloud.ply), structural checks only.
"""

from __future__ import annotations

import sys
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

import numpy as np
import open3d as o3d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from measurements.measurement_point import (  # noqa: E402
    EndpointProvenance,
    MeasurementPoint,
    MeasurementPointError,
    measurement_point_to_dict,
    point_from_cloud_index,
    point_from_coordinate,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REAL_PROCESSED_CLOUD_PATH = PROJECT_ROOT / "scans" / "processed" / "barracks_cloud.ply"


def _make_cloud(points):
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(np.asarray(points, dtype=float))
    return cloud


class TestPointFromCloudIndex(unittest.TestCase):
    def setUp(self):
        self.points = [
            [0.0, 0.0, 0.0],
            [1.0, 2.0, 3.0],
            [-5.0, -5.0, -5.0],
            [1e9, -1e9, 1e9],
        ]
        self.cloud = _make_cloud(self.points)

    def test_valid_index_returns_exact_coordinate(self):
        point = point_from_cloud_index(self.cloud, 1, "test_cloud")
        self.assertEqual(point.coordinate, (1.0, 2.0, 3.0))
        self.assertIs(point.provenance, EndpointProvenance.OBSERVED_POINT)
        self.assertEqual(point.source_label, "test_cloud")
        self.assertEqual(point.source_index, 1)
        self.assertEqual(point.nearest_observed_distance, 0.0)

    def test_index_zero_boundary(self):
        point = point_from_cloud_index(self.cloud, 0, "test_cloud")
        self.assertEqual(point.coordinate, (0.0, 0.0, 0.0))

    def test_last_index_boundary(self):
        point = point_from_cloud_index(self.cloud, len(self.points) - 1, "test_cloud")
        self.assertEqual(point.coordinate, (1e9, -1e9, 1e9))

    def test_large_coordinates_preserved_exactly(self):
        point = point_from_cloud_index(self.cloud, 3, "test_cloud")
        self.assertEqual(point.coordinate, (1e9, -1e9, 1e9))

    def test_negative_index_raises(self):
        with self.assertRaises(MeasurementPointError):
            point_from_cloud_index(self.cloud, -1, "test_cloud")

    def test_out_of_range_index_raises(self):
        with self.assertRaises(MeasurementPointError):
            point_from_cloud_index(self.cloud, len(self.points), "test_cloud")

    def test_non_integer_index_raises(self):
        with self.assertRaises(MeasurementPointError):
            point_from_cloud_index(self.cloud, 1.5, "test_cloud")

    def test_bool_index_raises(self):
        with self.assertRaises(MeasurementPointError):
            point_from_cloud_index(self.cloud, True, "test_cloud")

    def test_wrong_type_cloud_raises(self):
        with self.assertRaises(MeasurementPointError):
            point_from_cloud_index("not a cloud", 0, "test_cloud")

    def test_empty_cloud_raises(self):
        with self.assertRaises(MeasurementPointError):
            point_from_cloud_index(o3d.geometry.PointCloud(), 0, "test_cloud")

    def test_does_not_mutate_input_cloud(self):
        before = np.asarray(self.cloud.points).copy()
        point_from_cloud_index(self.cloud, 1, "test_cloud")
        after = np.asarray(self.cloud.points)
        np.testing.assert_array_equal(before, after)


class TestPointFromCoordinate(unittest.TestCase):
    def test_valid_coordinate_no_reference_cloud(self):
        point = point_from_coordinate((1.0, -2.0, 3.5), "manual_pick")
        self.assertEqual(point.coordinate, (1.0, -2.0, 3.5))
        self.assertIs(point.provenance, EndpointProvenance.USER_COORDINATE)
        self.assertIsNone(point.nearest_observed_distance)
        self.assertIsNone(point.source_index)

    def test_zero_coordinate(self):
        point = point_from_coordinate((0.0, 0.0, 0.0), "manual_pick")
        self.assertEqual(point.coordinate, (0.0, 0.0, 0.0))

    def test_sign_change_coordinates(self):
        point = point_from_coordinate((-1.0, 1.0, -1.0), "manual_pick")
        self.assertEqual(point.coordinate, (-1.0, 1.0, -1.0))

    def test_large_coordinate_values(self):
        point = point_from_coordinate((1e12, -1e12, 1e-12), "manual_pick")
        self.assertEqual(point.coordinate, (1e12, -1e12, 1e-12))

    def test_nan_component_raises(self):
        with self.assertRaises(MeasurementPointError):
            point_from_coordinate((float("nan"), 0.0, 0.0), "manual_pick")

    def test_inf_component_raises(self):
        with self.assertRaises(MeasurementPointError):
            point_from_coordinate((0.0, float("inf"), 0.0), "manual_pick")

    def test_wrong_length_raises(self):
        with self.assertRaises(MeasurementPointError):
            point_from_coordinate((1.0, 2.0), "manual_pick")

    def test_non_numeric_component_raises(self):
        with self.assertRaises(MeasurementPointError):
            point_from_coordinate(("a", "b", "c"), "manual_pick")

    def test_not_iterable_raises(self):
        with self.assertRaises(MeasurementPointError):
            point_from_coordinate(5, "manual_pick")

    def test_reference_cloud_computes_nearest_distance(self):
        cloud = _make_cloud([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0]])
        point = point_from_coordinate((1.0, 0.0, 0.0), "manual_pick", reference_cloud=cloud)
        self.assertAlmostEqual(point.nearest_observed_distance, 1.0)
        self.assertEqual(point.details["nearest_reference_index"], 0)

    def test_reference_cloud_exact_match_gives_zero_distance(self):
        cloud = _make_cloud([[2.0, 3.0, 4.0]])
        point = point_from_coordinate((2.0, 3.0, 4.0), "manual_pick", reference_cloud=cloud)
        self.assertEqual(point.nearest_observed_distance, 0.0)
        self.assertEqual(point.details["nearest_reference_index"], 0)

    def test_reference_cloud_picks_nearest_among_several(self):
        cloud = _make_cloud([[0.0, 0.0, 0.0], [5.0, 0.0, 0.0], [100.0, 0.0, 0.0]])
        point = point_from_coordinate((4.0, 0.0, 0.0), "manual_pick", reference_cloud=cloud)
        self.assertEqual(point.details["nearest_reference_index"], 1)
        self.assertAlmostEqual(point.nearest_observed_distance, 1.0)

    def test_wrong_type_reference_cloud_raises(self):
        with self.assertRaises(MeasurementPointError):
            point_from_coordinate((1.0, 2.0, 3.0), "manual_pick", reference_cloud="not a cloud")

    def test_empty_reference_cloud_raises(self):
        with self.assertRaises(MeasurementPointError):
            point_from_coordinate(
                (1.0, 2.0, 3.0), "manual_pick", reference_cloud=o3d.geometry.PointCloud()
            )

    def test_does_not_mutate_reference_cloud(self):
        cloud = _make_cloud([[0.0, 0.0, 0.0], [5.0, 0.0, 0.0]])
        before = np.asarray(cloud.points).copy()
        point_from_coordinate((1.0, 0.0, 0.0), "manual_pick", reference_cloud=cloud)
        after = np.asarray(cloud.points)
        np.testing.assert_array_equal(before, after)


class TestMeasurementPointImmutability(unittest.TestCase):
    def test_measurement_point_is_frozen(self):
        point = point_from_coordinate((1.0, 2.0, 3.0), "manual_pick")
        with self.assertRaises(FrozenInstanceError):
            point.coordinate = (9.0, 9.0, 9.0)


class TestMeasurementPointToDict(unittest.TestCase):
    def test_observed_point_dict_shape(self):
        cloud = _make_cloud([[1.0, 2.0, 3.0]])
        point = point_from_cloud_index(cloud, 0, "cloud_label")
        data = measurement_point_to_dict(point)
        self.assertEqual(data["coordinate"], [1.0, 2.0, 3.0])
        self.assertEqual(data["provenance"], "observed_point")
        self.assertEqual(data["source_label"], "cloud_label")
        self.assertEqual(data["source_index"], 0)
        self.assertEqual(data["nearest_observed_distance"], 0.0)
        self.assertEqual(data["details"], {})

    def test_user_coordinate_dict_shape(self):
        point = point_from_coordinate((1.0, 2.0, 3.0), "manual_pick")
        data = measurement_point_to_dict(point)
        self.assertEqual(data["provenance"], "user_coordinate")
        self.assertIsNone(data["source_index"])
        self.assertIsNone(data["nearest_observed_distance"])

    def test_wrong_type_raises(self):
        with self.assertRaises(MeasurementPointError):
            measurement_point_to_dict("not a measurement point")

    def test_dict_is_independent_copy(self):
        point = point_from_coordinate((1.0, 2.0, 3.0), "manual_pick", reference_cloud=_make_cloud([[0, 0, 0]]))
        data = measurement_point_to_dict(point)
        data["details"]["mutated"] = True
        self.assertNotIn("mutated", point.details)


@unittest.skipUnless(
    REAL_PROCESSED_CLOUD_PATH.exists(),
    "Real processed point cloud not present locally; skipping real-data integration test.",
)
class TestRealProcessedCloud(unittest.TestCase):
    def test_point_from_cloud_index_on_real_cloud(self):
        cloud = o3d.io.read_point_cloud(str(REAL_PROCESSED_CLOUD_PATH))
        point = point_from_cloud_index(cloud, 0, str(REAL_PROCESSED_CLOUD_PATH))
        self.assertIs(point.provenance, EndpointProvenance.OBSERVED_POINT)
        self.assertEqual(len(point.coordinate), 3)
        self.assertTrue(all(np.isfinite(v) for v in point.coordinate))

    def test_point_from_coordinate_against_real_cloud(self):
        cloud = o3d.io.read_point_cloud(str(REAL_PROCESSED_CLOUD_PATH))
        centroid = tuple(float(v) for v in np.asarray(cloud.points).mean(axis=0))
        point = point_from_coordinate(centroid, "centroid_pick", reference_cloud=cloud)
        self.assertIsNotNone(point.nearest_observed_distance)
        self.assertGreaterEqual(point.nearest_observed_distance, 0.0)


if __name__ == "__main__":
    unittest.main()
