"""Tests for geometry.outlier_removal.

Uses synthetic point clouds with deliberately injected far-away outliers
for all exact-value assertions, so the module's actual outlier-catching
behavior is verified, not assumed. A separate opt-in suite at the bottom
runs against a point cloud derived from the real JOHN RICK BARRACKS
export.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.outlier_removal import (  # noqa: E402
    OutlierRemovalError,
    remove_statistical_outliers,
)
from geometry.point_cloud_sampler import sample_mesh_to_point_cloud  # noqa: E402
from geometry.scan_loader import load_scan  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REAL_SCAN_PATH = PROJECT_ROOT / "scans" / "original" / "JOHN RICK BARRACKS.obj"


def _make_cloud_with_injected_outliers(
    num_inliers: int = 1000, num_outliers: int = 20, seed: int = 3
):
    """A cluster of inliers near the origin plus a handful of points far
    away. Returns (cloud, outlier_indices) where outlier_indices are the
    indices (into `cloud`) of the deliberately injected far points, so
    tests can check they were actually caught -- not just that *something*
    was removed."""
    rng = np.random.default_rng(seed)
    inliers = rng.random((num_inliers, 3))
    outliers = np.full((num_outliers, 3), 100.0) + rng.random((num_outliers, 3))
    all_points = np.vstack([inliers, outliers])

    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(all_points)
    cloud.colors = o3d.utility.Vector3dVector(np.tile([0.5, 0.5, 0.5], (len(all_points), 1)))

    outlier_indices = list(range(num_inliers, num_inliers + num_outliers))
    return cloud, outlier_indices


class TestInputValidation(unittest.TestCase):
    def setUp(self):
        self.cloud, _ = _make_cloud_with_injected_outliers()

    def test_wrong_type_raises(self):
        with self.assertRaises(OutlierRemovalError):
            remove_statistical_outliers("not a cloud", 20, 2.0)

    def test_empty_cloud_raises(self):
        empty = o3d.geometry.PointCloud()
        with self.assertRaises(OutlierRemovalError):
            remove_statistical_outliers(empty, 20, 2.0)

    def test_zero_nb_neighbors_raises(self):
        with self.assertRaises(OutlierRemovalError):
            remove_statistical_outliers(self.cloud, 0, 2.0)

    def test_negative_nb_neighbors_raises(self):
        with self.assertRaises(OutlierRemovalError):
            remove_statistical_outliers(self.cloud, -5, 2.0)

    def test_non_int_nb_neighbors_raises(self):
        with self.assertRaises(OutlierRemovalError):
            remove_statistical_outliers(self.cloud, 20.5, 2.0)

    def test_bool_nb_neighbors_raises(self):
        with self.assertRaises(OutlierRemovalError):
            remove_statistical_outliers(self.cloud, True, 2.0)

    def test_zero_std_ratio_raises(self):
        with self.assertRaises(OutlierRemovalError):
            remove_statistical_outliers(self.cloud, 20, 0.0)

    def test_negative_std_ratio_raises(self):
        with self.assertRaises(OutlierRemovalError):
            remove_statistical_outliers(self.cloud, 20, -1.0)

    def test_nan_std_ratio_raises(self):
        with self.assertRaises(OutlierRemovalError):
            remove_statistical_outliers(self.cloud, 20, float("nan"))

    def test_inf_std_ratio_raises(self):
        with self.assertRaises(OutlierRemovalError):
            remove_statistical_outliers(self.cloud, 20, float("inf"))


class TestCatchesInjectedOutliers(unittest.TestCase):
    def setUp(self):
        self.cloud, self.injected_outlier_indices = _make_cloud_with_injected_outliers(
            num_inliers=1000, num_outliers=20
        )

    def test_all_injected_outliers_are_removed(self):
        result = remove_statistical_outliers(self.cloud, nb_neighbors=20, std_ratio=2.0)
        self.assertTrue(set(self.injected_outlier_indices).issubset(set(result.removed_indices)))

    def test_most_inliers_are_kept(self):
        result = remove_statistical_outliers(self.cloud, nb_neighbors=20, std_ratio=2.0)
        inlier_indices = set(range(1000))
        kept_inliers = inlier_indices - set(result.removed_indices)
        self.assertGreater(len(kept_inliers), 900)  # well over 90% of real inliers kept

    def test_point_counts_are_consistent(self):
        result = remove_statistical_outliers(self.cloud, nb_neighbors=20, std_ratio=2.0)
        self.assertEqual(result.point_count_before, 1020)
        self.assertEqual(result.point_count_after, 1020 - result.removed_count)
        self.assertEqual(len(result.point_cloud.points), result.point_count_after)
        self.assertEqual(len(result.removed_point_cloud.points), result.removed_count)
        self.assertAlmostEqual(result.removed_fraction, result.removed_count / 1020)

    def test_removed_indices_are_into_original_cloud(self):
        result = remove_statistical_outliers(self.cloud, nb_neighbors=20, std_ratio=2.0)
        original_points = np.asarray(self.cloud.points)
        for idx in self.injected_outlier_indices:
            self.assertTrue(np.all(original_points[idx] >= 99.0))


class TestOverCleaningWarning(unittest.TestCase):
    def test_aggressive_std_ratio_warns_about_over_cleaning(self):
        cloud, _ = _make_cloud_with_injected_outliers(num_inliers=1000, num_outliers=20)
        # An unreasonably strict std_ratio removes far more than noise
        # (~27% of this synthetic cloud, well above a 20% caution
        # threshold passed explicitly here to exercise the warning).
        result = remove_statistical_outliers(
            cloud, nb_neighbors=20, std_ratio=0.01, over_cleaning_warning_fraction=0.2
        )
        self.assertGreater(result.removed_fraction, 0.2)
        self.assertTrue(any("over-cleaning" in w for w in result.warnings))

    def test_lenient_setting_with_no_removal_warns(self):
        cloud, _ = _make_cloud_with_injected_outliers(num_inliers=200, num_outliers=0)
        result = remove_statistical_outliers(cloud, nb_neighbors=10, std_ratio=10.0)
        self.assertEqual(result.removed_count, 0)
        self.assertTrue(any("No points were removed" in w for w in result.warnings))

    def test_small_nb_neighbors_warns(self):
        cloud, _ = _make_cloud_with_injected_outliers(num_inliers=200, num_outliers=5)
        result = remove_statistical_outliers(cloud, nb_neighbors=2, std_ratio=2.0)
        self.assertTrue(any("very small" in w for w in result.warnings))

    def test_nb_neighbors_exceeding_point_count_warns(self):
        cloud, _ = _make_cloud_with_injected_outliers(num_inliers=10, num_outliers=2)
        result = remove_statistical_outliers(cloud, nb_neighbors=1000, std_ratio=2.0)
        self.assertTrue(any("nearly every point's neighborhood" in w for w in result.warnings))


class TestPreservesOriginalCloud(unittest.TestCase):
    def test_removal_does_not_mutate_input(self):
        cloud, _ = _make_cloud_with_injected_outliers()
        points_before = np.asarray(cloud.points).copy()
        colors_before = np.asarray(cloud.colors).copy()

        remove_statistical_outliers(cloud, nb_neighbors=20, std_ratio=2.0)

        np.testing.assert_array_equal(np.asarray(cloud.points), points_before)
        np.testing.assert_array_equal(np.asarray(cloud.colors), colors_before)


class TestRealScanExport(unittest.TestCase):
    """Opt-in: sample the real scan mesh into a point cloud, then run
    outlier removal on that. Skips cleanly if the real scan isn't present.
    Keeps the intermediate point count modest; writes nothing to disk."""

    @unittest.skipUnless(
        REAL_SCAN_PATH.exists(), f"Real scan export not found at {REAL_SCAN_PATH}"
    )
    def test_removes_outliers_from_real_scan_derived_cloud(self):
        loaded = load_scan(REAL_SCAN_PATH)
        sampling_result = sample_mesh_to_point_cloud(loaded.geometry, 20000, method="uniform")
        cloud = sampling_result.point_cloud

        result = remove_statistical_outliers(cloud, nb_neighbors=16, std_ratio=2.0)

        self.assertEqual(result.point_count_before, 20000)
        self.assertEqual(result.point_count_after, 20000 - result.removed_count)
        self.assertLess(result.removed_fraction, 0.3)  # a clean synthetic-sampled cloud


if __name__ == "__main__":
    unittest.main()
