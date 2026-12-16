"""Tests for geometry.multi_plane_detector.

Uses synthetic multi-plane fixtures (a room-corner scene: one floor and
two walls, plus scattered off-plane noise) for exact-count assertions on
how many planes get recovered and why detection stops, plus explicit
index-accounting checks (every original point ends up in exactly one
plane's inliers or the final unassigned remainder). A separate opt-in
suite at the bottom runs against the real processed point cloud from
Virgin 2 (scans/processed/barracks_cloud.ply), structural checks only.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.multi_plane_detector import (  # noqa: E402
    MultiPlaneDetectionError,
    detect_planes,
)
from geometry.scan_loader import load_scan  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REAL_PROCESSED_CLOUD_PATH = PROJECT_ROOT / "scans" / "processed" / "barracks_cloud.ply"


def _make_room_corner_cloud(
    points_per_plane: int = 800,
    num_outliers: int = 50,
    seed: int = 11,
    noise_std: float = 0.002,
    extent: float = 5.0,
):
    """Floor (z=0) + two walls (x=0, y=0) over [0, extent] x [0, extent],
    each a distinct plane (different orientation or offset), plus a
    cluster of points far from all three planes. Returns
    (cloud, plane_index_ranges, outlier_index_range) where
    plane_index_ranges is a list of (start, end) exclusive ranges, one
    per real plane, in the order floor/wall-x/wall-y."""
    rng = np.random.default_rng(seed)

    def _noisy(fixed_axis: int, fixed_value: float):
        free_coords = rng.uniform(0.0, extent, size=(points_per_plane, 2))
        pts = np.zeros((points_per_plane, 3))
        free_axes = [a for a in range(3) if a != fixed_axis]
        pts[:, free_axes[0]] = free_coords[:, 0]
        pts[:, free_axes[1]] = free_coords[:, 1]
        pts[:, fixed_axis] = fixed_value + rng.normal(0, noise_std, size=points_per_plane)
        return pts

    floor_pts = _noisy(fixed_axis=2, fixed_value=0.0)
    wall_x_pts = _noisy(fixed_axis=0, fixed_value=0.0)
    wall_y_pts = _noisy(fixed_axis=1, fixed_value=0.0)

    # Outliers: far off in a region none of the three planes pass through.
    outlier_pts = rng.uniform(extent * 2, extent * 2.5, size=(num_outliers, 3))

    all_points = np.vstack([floor_pts, wall_x_pts, wall_y_pts, outlier_pts])
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(all_points)

    n = points_per_plane
    plane_ranges = [(0, n), (n, 2 * n), (2 * n, 3 * n)]
    outlier_range = (3 * n, 3 * n + num_outliers)
    return cloud, plane_ranges, outlier_range


class TestInputValidation(unittest.TestCase):
    def setUp(self):
        self.cloud, _, _ = _make_room_corner_cloud()

    def test_wrong_type_raises(self):
        with self.assertRaises(MultiPlaneDetectionError):
            detect_planes("not a cloud", 0.02, 3, 500, max_planes=3)

    def test_empty_cloud_raises(self):
        empty = o3d.geometry.PointCloud()
        with self.assertRaises(MultiPlaneDetectionError):
            detect_planes(empty, 0.02, 3, 500, max_planes=3)

    def test_no_stopping_rule_raises(self):
        with self.assertRaises(MultiPlaneDetectionError):
            detect_planes(self.cloud, 0.02, 3, 500)

    def test_bool_max_planes_raises(self):
        with self.assertRaises(MultiPlaneDetectionError):
            detect_planes(self.cloud, 0.02, 3, 500, max_planes=True)

    def test_zero_max_planes_raises(self):
        with self.assertRaises(MultiPlaneDetectionError):
            detect_planes(self.cloud, 0.02, 3, 500, max_planes=0)

    def test_non_int_min_inlier_count_raises(self):
        with self.assertRaises(MultiPlaneDetectionError):
            detect_planes(self.cloud, 0.02, 3, 500, min_inlier_count=10.5)

    def test_zero_min_inlier_fraction_raises(self):
        with self.assertRaises(MultiPlaneDetectionError):
            detect_planes(self.cloud, 0.02, 3, 500, min_inlier_fraction=0.0)

    def test_min_inlier_fraction_above_one_raises(self):
        with self.assertRaises(MultiPlaneDetectionError):
            detect_planes(self.cloud, 0.02, 3, 500, min_inlier_fraction=1.5)

    def test_negative_min_remaining_points_raises(self):
        with self.assertRaises(MultiPlaneDetectionError):
            detect_planes(self.cloud, 0.02, 3, 500, max_planes=3, min_remaining_points=-1)

    def test_bool_min_remaining_points_raises(self):
        with self.assertRaises(MultiPlaneDetectionError):
            detect_planes(self.cloud, 0.02, 3, 500, max_planes=3, min_remaining_points=True)


class TestRoomCornerRecovery(unittest.TestCase):
    def setUp(self):
        o3d.utility.random.seed(42)
        self.cloud, self.plane_ranges, self.outlier_range = _make_room_corner_cloud()
        self.result = detect_planes(
            self.cloud,
            distance_threshold=0.02,
            ransac_n=3,
            num_iterations=1000,
            min_inlier_count=200,
        )

    def test_recovers_exactly_three_planes(self):
        self.assertEqual(len(self.result.planes), 3)

    def test_stops_because_remaining_points_are_too_few(self):
        self.assertEqual(self.result.stopping_reason, "plane_below_min_inlier_count")

    def test_each_plane_has_close_to_expected_inlier_count(self):
        # A small handful of points right at a shared edge between two
        # planes can legitimately fall within distance_threshold of
        # both -- this allows that slack rather than asserting an exact
        # partition at the edge.
        expected_per_plane = self.plane_ranges[0][1] - self.plane_ranges[0][0]
        for plane in self.result.planes:
            self.assertGreaterEqual(plane.inlier_count, int(expected_per_plane * 0.95))
            self.assertLessEqual(plane.inlier_count, int(expected_per_plane * 1.05))

    def test_full_point_accounting_no_overlap_no_gaps(self):
        total_points = len(self.cloud.points)
        all_indices: list[int] = []
        for plane in self.result.planes:
            all_indices.extend(plane.inlier_indices)
        all_indices.extend(self.result.unassigned_indices)

        self.assertEqual(len(all_indices), total_points)  # no duplicates, nothing dropped
        self.assertEqual(set(all_indices), set(range(total_points)))

    def test_plane_indices_are_pairwise_disjoint(self):
        seen: set[int] = set()
        for plane in self.result.planes:
            plane_set = set(plane.inlier_indices)
            self.assertEqual(seen & plane_set, set())
            seen |= plane_set

    def test_unassigned_cloud_matches_unassigned_indices(self):
        self.assertEqual(len(self.result.unassigned_cloud.points), len(self.result.unassigned_indices))

    def test_outlier_points_end_up_unassigned_not_in_a_plane(self):
        plane_index_set: set[int] = set()
        for plane in self.result.planes:
            plane_index_set |= set(plane.inlier_indices)
        for idx in range(*self.outlier_range):
            self.assertNotIn(idx, plane_index_set)


class TestStoppingRules(unittest.TestCase):
    def test_max_planes_stops_detection_early(self):
        o3d.utility.random.seed(1)
        cloud, _, _ = _make_room_corner_cloud()
        result = detect_planes(
            cloud, distance_threshold=0.02, ransac_n=3, num_iterations=500, max_planes=1
        )
        self.assertEqual(len(result.planes), 1)
        self.assertEqual(result.stopping_reason, "max_planes_reached")

    def test_min_inlier_fraction_stops_detection(self):
        o3d.utility.random.seed(2)
        cloud, plane_ranges, _ = _make_room_corner_cloud()
        total = len(cloud.points)
        one_plane_count = plane_ranges[0][1] - plane_ranges[0][0]
        # Require a fraction only one plane's worth of points can satisfy.
        fraction = (one_plane_count * 0.9) / total
        result = detect_planes(
            cloud,
            distance_threshold=0.02,
            ransac_n=3,
            num_iterations=500,
            min_inlier_fraction=fraction,
        )
        self.assertGreaterEqual(len(result.planes), 1)
        self.assertEqual(result.stopping_reason, "plane_below_min_inlier_fraction")

    def test_insufficient_points_remaining_when_a_single_plane_consumes_everything(self):
        rng = np.random.default_rng(5)
        xy = rng.uniform(0, 1, size=(10, 2))
        pts = np.column_stack([xy, np.zeros(10)])  # exactly 10 coplanar points, no noise
        cloud = o3d.geometry.PointCloud()
        cloud.points = o3d.utility.Vector3dVector(pts)

        result = detect_planes(
            cloud, distance_threshold=0.01, ransac_n=3, num_iterations=200, min_inlier_count=1
        )
        self.assertEqual(len(result.planes), 1)
        self.assertEqual(result.planes[0].inlier_count, 10)
        self.assertEqual(result.stopping_reason, "insufficient_points_remaining")
        self.assertEqual(result.unassigned_indices, [])

    def test_min_remaining_points_stops_before_exhaustion(self):
        rng = np.random.default_rng(6)
        xy = rng.uniform(0, 1, size=(20, 2))
        pts = np.column_stack([xy, np.zeros(20)])
        cloud = o3d.geometry.PointCloud()
        cloud.points = o3d.utility.Vector3dVector(pts)

        result = detect_planes(
            cloud,
            distance_threshold=0.01,
            ransac_n=3,
            num_iterations=200,
            min_inlier_count=1,
            min_remaining_points=100,  # higher than the cloud itself
        )
        self.assertEqual(len(result.planes), 0)
        self.assertEqual(result.stopping_reason, "below_min_remaining_points")
        self.assertEqual(len(result.unassigned_indices), 20)


class TestPreservesOriginalCloud(unittest.TestCase):
    def test_detection_does_not_mutate_input(self):
        cloud, _, _ = _make_room_corner_cloud()
        points_before = np.asarray(cloud.points).copy()

        detect_planes(cloud, distance_threshold=0.02, ransac_n=3, num_iterations=500, max_planes=3)

        np.testing.assert_array_equal(np.asarray(cloud.points), points_before)
        self.assertEqual(len(cloud.points), len(points_before))


class TestRealScanExport(unittest.TestCase):
    """Opt-in: detect a modest number of planes in the real processed
    point cloud produced by Virgin 2. Skips cleanly if that file isn't
    present. Structural checks only -- no claim about which real
    surfaces were found."""

    @unittest.skipUnless(
        REAL_PROCESSED_CLOUD_PATH.exists(),
        f"Real processed point cloud not found at {REAL_PROCESSED_CLOUD_PATH}",
    )
    def test_detects_planes_in_real_processed_cloud(self):
        loaded = load_scan(REAL_PROCESSED_CLOUD_PATH)
        cloud = loaded.geometry
        total_points = len(cloud.points)

        result = detect_planes(
            cloud,
            distance_threshold=0.02,
            ransac_n=3,
            num_iterations=300,
            max_planes=3,
            min_inlier_count=500,
        )

        self.assertGreaterEqual(len(result.planes), 1)
        all_indices: list[int] = []
        for plane in result.planes:
            all_indices.extend(plane.inlier_indices)
        all_indices.extend(result.unassigned_indices)
        self.assertEqual(len(all_indices), total_points)
        self.assertEqual(set(all_indices), set(range(total_points)))


if __name__ == "__main__":
    unittest.main()
