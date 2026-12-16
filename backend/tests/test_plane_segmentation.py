"""Tests for geometry.plane_segmentation.

Uses a synthetic noisy plane plus deliberately off-plane outliers for all
exact-value-style assertions, with tolerances appropriate to RANSAC's
stochastic nature (see module docstring in plane_segmentation.py on
normal sign ambiguity). A separate opt-in suite at the bottom runs
against the real processed point cloud from Virgin 2
(scans/processed/barracks_cloud.ply), structural checks only.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.plane_segmentation import (  # noqa: E402
    PlaneSegmentationError,
    segment_single_plane,
)
from geometry.scan_loader import load_scan  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REAL_PROCESSED_CLOUD_PATH = PROJECT_ROOT / "scans" / "processed" / "barracks_cloud.ply"


def _make_planar_cloud_with_outliers(
    num_inliers: int = 2000,
    num_outliers: int = 200,
    seed: int = 7,
    noise_std: float = 0.002,
    plane_z: float = 5.0,
    extent: float = 2.0,
):
    """A flat horizontal plane at z=plane_z with small Gaussian noise,
    plus a cluster of points well off that plane. Returns
    (cloud, inlier_index_range, outlier_index_range)."""
    rng = np.random.default_rng(seed)
    xy = rng.uniform(-extent, extent, size=(num_inliers, 2))
    z = np.full(num_inliers, plane_z) + rng.normal(0, noise_std, size=num_inliers)
    inlier_points = np.column_stack([xy, z])

    outlier_xy = rng.uniform(-extent * 3, extent * 3, size=(num_outliers, 2))
    outlier_z = rng.uniform(-10.0, -2.0, size=num_outliers)  # far below the plane
    outlier_points = np.column_stack([outlier_xy, outlier_z])

    all_points = np.vstack([inlier_points, outlier_points])
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(all_points)

    return cloud, list(range(num_inliers)), list(range(num_inliers, num_inliers + num_outliers))


class TestInputValidation(unittest.TestCase):
    def setUp(self):
        self.cloud, _, _ = _make_planar_cloud_with_outliers()

    def test_wrong_type_raises(self):
        with self.assertRaises(PlaneSegmentationError):
            segment_single_plane("not a cloud", 0.02, 3, 1000)

    def test_empty_cloud_raises(self):
        empty = o3d.geometry.PointCloud()
        with self.assertRaises(PlaneSegmentationError):
            segment_single_plane(empty, 0.02, 3, 1000)

    def test_zero_distance_threshold_raises(self):
        with self.assertRaises(PlaneSegmentationError):
            segment_single_plane(self.cloud, 0.0, 3, 1000)

    def test_negative_distance_threshold_raises(self):
        with self.assertRaises(PlaneSegmentationError):
            segment_single_plane(self.cloud, -0.5, 3, 1000)

    def test_nan_distance_threshold_raises(self):
        with self.assertRaises(PlaneSegmentationError):
            segment_single_plane(self.cloud, float("nan"), 3, 1000)

    def test_inf_distance_threshold_raises(self):
        with self.assertRaises(PlaneSegmentationError):
            segment_single_plane(self.cloud, float("inf"), 3, 1000)

    def test_non_int_ransac_n_raises(self):
        with self.assertRaises(PlaneSegmentationError):
            segment_single_plane(self.cloud, 0.02, 3.5, 1000)

    def test_bool_ransac_n_raises(self):
        with self.assertRaises(PlaneSegmentationError):
            segment_single_plane(self.cloud, 0.02, True, 1000)

    def test_ransac_n_below_three_raises(self):
        with self.assertRaises(PlaneSegmentationError):
            segment_single_plane(self.cloud, 0.02, 2, 1000)

    def test_ransac_n_exceeding_point_count_raises(self):
        tiny_cloud = o3d.geometry.PointCloud()
        tiny_cloud.points = o3d.utility.Vector3dVector(np.zeros((2, 3)))
        with self.assertRaises(PlaneSegmentationError):
            segment_single_plane(tiny_cloud, 0.02, 3, 1000)

    def test_zero_num_iterations_raises(self):
        with self.assertRaises(PlaneSegmentationError):
            segment_single_plane(self.cloud, 0.02, 3, 0)

    def test_negative_num_iterations_raises(self):
        with self.assertRaises(PlaneSegmentationError):
            segment_single_plane(self.cloud, 0.02, 3, -10)

    def test_bool_num_iterations_raises(self):
        with self.assertRaises(PlaneSegmentationError):
            segment_single_plane(self.cloud, 0.02, 3, True)


class TestSyntheticPlaneRecovery(unittest.TestCase):
    def setUp(self):
        o3d.utility.random.seed(42)
        self.cloud, self.inlier_range, self.outlier_range = _make_planar_cloud_with_outliers()
        self.result = segment_single_plane(
            self.cloud, distance_threshold=0.02, ransac_n=3, num_iterations=1000
        )

    def test_normal_is_unit_length(self):
        length = np.linalg.norm(np.array(self.result.normal))
        self.assertAlmostEqual(length, 1.0, places=6)

    def test_normal_is_close_to_vertical_axis(self):
        # Sign-ambiguous: the fitted normal may point either +Z or -Z.
        angular_cosine = abs(self.result.normal[2])
        self.assertGreater(angular_cosine, 0.999)  # within ~2.6 degrees of vertical

    def test_almost_all_true_inliers_recovered(self):
        num_true_inliers = len(self.inlier_range)
        self.assertGreaterEqual(self.result.inlier_count, int(num_true_inliers * 0.98))
        self.assertLessEqual(self.result.inlier_count, num_true_inliers)

    def test_no_true_outliers_misclassified_as_inliers(self):
        inlier_index_set = set(self.result.inlier_indices)
        num_true_inliers = len(self.inlier_range)
        misclassified = [i for i in self.outlier_range if i in inlier_index_set]
        self.assertEqual(misclassified, [])
        self.assertLessEqual(self.result.inlier_count, num_true_inliers)

    def test_inlier_and_outlier_counts_partition_the_cloud(self):
        total_points = len(self.cloud.points)
        self.assertEqual(self.result.inlier_count + self.result.outlier_count, total_points)
        self.assertEqual(len(self.result.inlier_cloud.points), self.result.inlier_count)
        self.assertEqual(len(self.result.outlier_cloud.points), self.result.outlier_count)

    def test_inlier_fraction_matches_counts(self):
        total_points = len(self.cloud.points)
        self.assertAlmostEqual(self.result.inlier_fraction, self.result.inlier_count / total_points)

    def test_parameters_echoed_back(self):
        self.assertEqual(self.result.distance_threshold, 0.02)
        self.assertEqual(self.result.ransac_n, 3)
        self.assertEqual(self.result.num_iterations, 1000)


class TestPreservesOriginalCloud(unittest.TestCase):
    def test_segmentation_does_not_mutate_input(self):
        cloud, _, _ = _make_planar_cloud_with_outliers()
        points_before = np.asarray(cloud.points).copy()

        segment_single_plane(cloud, distance_threshold=0.02, ransac_n=3, num_iterations=500)

        np.testing.assert_array_equal(np.asarray(cloud.points), points_before)
        self.assertEqual(len(cloud.points), len(points_before))


class TestRealScanExport(unittest.TestCase):
    """Opt-in: segment one plane from the real processed point cloud
    produced by Virgin 2. Skips cleanly if that file isn't present.
    Structural checks only -- no claim about which real surface was found."""

    @unittest.skipUnless(
        REAL_PROCESSED_CLOUD_PATH.exists(),
        f"Real processed point cloud not found at {REAL_PROCESSED_CLOUD_PATH}",
    )
    def test_segments_a_plane_from_real_processed_cloud(self):
        loaded = load_scan(REAL_PROCESSED_CLOUD_PATH)
        cloud = loaded.geometry

        result = segment_single_plane(
            cloud, distance_threshold=0.02, ransac_n=3, num_iterations=1000
        )

        self.assertGreater(result.inlier_count, 0)
        self.assertEqual(result.inlier_count + result.outlier_count, len(cloud.points))
        normal_length = np.linalg.norm(np.array(result.normal))
        self.assertAlmostEqual(normal_length, 1.0, places=6)


if __name__ == "__main__":
    unittest.main()
