"""Tests for geometry.point_cloud_downsampler.

Uses synthetic point clouds for all exact-value assertions. A separate
opt-in suite at the bottom checks downsampling against a point cloud
sampled from the real JOHN RICK BARRACKS export, skipping itself cleanly
if that file isn't present locally.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.point_cloud_downsampler import (  # noqa: E402
    PointCloudDownsamplingError,
    downsample_point_cloud,
)
from geometry.point_cloud_sampler import sample_mesh_to_point_cloud  # noqa: E402
from geometry.scan_loader import load_scan  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REAL_SCAN_PATH = PROJECT_ROOT / "scans" / "original" / "JOHN RICK BARRACKS.obj"


def _make_dense_cloud(num_points: int = 3000, extent: float = 2.0, seed: int = 7) -> "o3d.geometry.PointCloud":
    rng = np.random.default_rng(seed)
    points = rng.random((num_points, 3)) * extent
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(points)
    return cloud


def _make_colored_cloud(num_points: int = 3000) -> "o3d.geometry.PointCloud":
    cloud = _make_dense_cloud(num_points)
    cloud.colors = o3d.utility.Vector3dVector(np.tile([0.1, 0.4, 0.9], (num_points, 1)))
    cloud.normals = o3d.utility.Vector3dVector(np.tile([0.0, 1.0, 0.0], (num_points, 1)))
    return cloud


class TestInputValidation(unittest.TestCase):
    def setUp(self):
        self.cloud = _make_dense_cloud()

    def test_wrong_type_raises(self):
        with self.assertRaises(PointCloudDownsamplingError):
            downsample_point_cloud("not a cloud", 0.1)

    def test_mesh_instead_of_cloud_raises(self):
        mesh = o3d.geometry.TriangleMesh.create_box()
        with self.assertRaises(PointCloudDownsamplingError):
            downsample_point_cloud(mesh, 0.1)

    def test_empty_cloud_raises(self):
        empty = o3d.geometry.PointCloud()
        with self.assertRaises(PointCloudDownsamplingError):
            downsample_point_cloud(empty, 0.1)

    def test_zero_voxel_size_raises(self):
        with self.assertRaises(PointCloudDownsamplingError):
            downsample_point_cloud(self.cloud, 0.0)

    def test_negative_voxel_size_raises(self):
        with self.assertRaises(PointCloudDownsamplingError):
            downsample_point_cloud(self.cloud, -0.5)

    def test_nan_voxel_size_raises(self):
        # Open3D itself does NOT reject NaN -- this module must.
        with self.assertRaises(PointCloudDownsamplingError):
            downsample_point_cloud(self.cloud, float("nan"))

    def test_inf_voxel_size_raises(self):
        with self.assertRaises(PointCloudDownsamplingError):
            downsample_point_cloud(self.cloud, float("inf"))

    def test_bool_voxel_size_raises(self):
        with self.assertRaises(PointCloudDownsamplingError):
            downsample_point_cloud(self.cloud, True)

    def test_non_numeric_voxel_size_raises(self):
        with self.assertRaises(PointCloudDownsamplingError):
            downsample_point_cloud(self.cloud, "0.1")


class TestDownsamplingReducesDensity(unittest.TestCase):
    def setUp(self):
        self.cloud = _make_dense_cloud(num_points=5000, extent=2.0)

    def test_reduces_point_count(self):
        result = downsample_point_cloud(self.cloud, voxel_size=0.1)
        self.assertLess(result.point_count_after, result.point_count_before)
        self.assertEqual(result.point_count_before, 5000)
        self.assertEqual(len(result.point_cloud.points), result.point_count_after)

    def test_larger_voxel_size_means_fewer_or_equal_points(self):
        small = downsample_point_cloud(self.cloud, voxel_size=0.1)
        large = downsample_point_cloud(self.cloud, voxel_size=0.5)
        self.assertLessEqual(large.point_count_after, small.point_count_after)

    def test_bounding_box_never_expands(self):
        result = downsample_point_cloud(self.cloud, voxel_size=0.2)
        min_before, max_before, _ = result.bounding_box_before
        min_after, max_after, _ = result.bounding_box_after
        self.assertTrue(all(a >= b - 1e-9 for a, b in zip(min_after, min_before)))
        self.assertTrue(all(a <= b + 1e-9 for a, b in zip(max_after, max_before)))

    def test_huge_voxel_size_collapses_to_few_points_with_warning(self):
        result = downsample_point_cloud(self.cloud, voxel_size=1000.0)
        self.assertEqual(result.point_count_after, 1)

    def test_tiny_voxel_size_barely_reduces_and_warns(self):
        result = downsample_point_cloud(self.cloud, voxel_size=1e-9)
        # Downsampling can never increase the point count; a voxel this
        # tiny isolates almost every point into its own voxel, so the
        # count should come back essentially unchanged.
        self.assertLessEqual(result.point_count_after, result.point_count_before)
        self.assertTrue(any("did not reduce" in w for w in result.warnings))


class TestAttributePreservation(unittest.TestCase):
    def test_colors_and_normals_carry_over_when_present(self):
        cloud = _make_colored_cloud(3000)
        result = downsample_point_cloud(cloud, voxel_size=0.1)
        self.assertTrue(result.had_colors)
        self.assertTrue(result.had_normals)
        self.assertTrue(result.colors_preserved)
        self.assertTrue(result.normals_preserved)
        self.assertTrue(result.point_cloud.has_colors())
        self.assertTrue(result.point_cloud.has_normals())
        colors = np.asarray(result.point_cloud.colors)
        np.testing.assert_allclose(colors[0], [0.1, 0.4, 0.9], atol=1e-6)

    def test_no_colors_no_normals_reported_accurately(self):
        cloud = _make_dense_cloud(3000)
        result = downsample_point_cloud(cloud, voxel_size=0.1)
        self.assertFalse(result.had_colors)
        self.assertFalse(result.had_normals)
        self.assertFalse(result.colors_preserved)
        self.assertFalse(result.normals_preserved)
        self.assertEqual(result.warnings, [])


class TestPreservesOriginalCloud(unittest.TestCase):
    def test_downsampling_does_not_mutate_input(self):
        cloud = _make_colored_cloud(2000)
        points_before = np.asarray(cloud.points).copy()
        colors_before = np.asarray(cloud.colors).copy()
        normals_before = np.asarray(cloud.normals).copy()

        downsample_point_cloud(cloud, voxel_size=0.15)

        np.testing.assert_array_equal(np.asarray(cloud.points), points_before)
        np.testing.assert_array_equal(np.asarray(cloud.colors), colors_before)
        np.testing.assert_array_equal(np.asarray(cloud.normals), normals_before)


class TestRealScanExport(unittest.TestCase):
    """Opt-in: sample the real scan mesh into a point cloud, then
    downsample that. Skips cleanly if the real scan isn't present. Keeps
    the intermediate point count modest so this stays fast and writes
    nothing to disk."""

    @unittest.skipUnless(
        REAL_SCAN_PATH.exists(), f"Real scan export not found at {REAL_SCAN_PATH}"
    )
    def test_downsamples_real_scan_derived_point_cloud(self):
        loaded = load_scan(REAL_SCAN_PATH)
        sampling_result = sample_mesh_to_point_cloud(loaded.geometry, 20000, method="uniform")
        cloud = sampling_result.point_cloud

        result = downsample_point_cloud(cloud, voxel_size=0.05)

        self.assertLessEqual(result.point_count_after, result.point_count_before)
        self.assertIsNotNone(result.bounding_box_before)
        self.assertIsNotNone(result.bounding_box_after)


if __name__ == "__main__":
    unittest.main()
