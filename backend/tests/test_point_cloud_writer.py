"""Tests for geometry.point_cloud_writer."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.point_cloud_writer import (  # noqa: E402
    PointCloudWriteError,
    is_inside_original_scans_dir,
    save_processed_point_cloud,
)


def _make_cloud(num_points: int = 50) -> "o3d.geometry.PointCloud":
    rng = np.random.default_rng(5)
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(rng.random((num_points, 3)))
    return cloud


class TestIsInsideOriginalScansDir(unittest.TestCase):
    def test_detects_scans_original(self):
        self.assertTrue(is_inside_original_scans_dir(Path("project/scans/original/foo.ply")))

    def test_case_insensitive(self):
        self.assertTrue(is_inside_original_scans_dir(Path("project/Scans/Original/foo.ply")))

    def test_scans_processed_is_not_flagged(self):
        self.assertFalse(is_inside_original_scans_dir(Path("project/scans/processed/foo.ply")))

    def test_unrelated_path_is_not_flagged(self):
        self.assertFalse(is_inside_original_scans_dir(Path("project/output/foo.ply")))

    def test_original_without_scans_parent_is_not_flagged(self):
        self.assertFalse(is_inside_original_scans_dir(Path("project/original/foo.ply")))


class TestSaveProcessedPointCloud(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.source_scan = self.tmp_path / "original.obj"
        self.source_scan.write_text("fake obj")
        self.cloud = _make_cloud()

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_writes_ply_file(self):
        destination = self.tmp_path / "processed" / "cloud.ply"
        written = save_processed_point_cloud(self.cloud, destination, self.source_scan)
        self.assertTrue(written.exists())

        reloaded = o3d.io.read_point_cloud(str(written))
        self.assertEqual(len(reloaded.points), len(self.cloud.points))

    def test_wrong_type_raises(self):
        with self.assertRaises(PointCloudWriteError):
            save_processed_point_cloud("not a cloud", self.tmp_path / "c.ply", self.source_scan)

    def test_empty_cloud_raises(self):
        empty = o3d.geometry.PointCloud()
        with self.assertRaises(PointCloudWriteError):
            save_processed_point_cloud(empty, self.tmp_path / "c.ply", self.source_scan)

    def test_non_ply_extension_raises(self):
        with self.assertRaises(PointCloudWriteError):
            save_processed_point_cloud(self.cloud, self.tmp_path / "c.pcd", self.source_scan)

    def test_refuses_to_overwrite_original_scan_path(self):
        # destination resolving to the exact same file as source_scan_path
        # must be refused outright, regardless of the .ply extension check
        # (here destination intentionally shares the source's actual path).
        source_as_ply = self.tmp_path / "shared.ply"
        source_as_ply.write_text("placeholder")
        with self.assertRaises(PointCloudWriteError):
            save_processed_point_cloud(self.cloud, source_as_ply, source_as_ply)

    def test_refuses_destination_inside_scans_original(self):
        destination = self.tmp_path / "scans" / "original" / "sneaky.ply"
        with self.assertRaises(PointCloudWriteError):
            save_processed_point_cloud(self.cloud, destination, self.source_scan)

    def test_allows_destination_inside_scans_processed(self):
        destination = self.tmp_path / "scans" / "processed" / "cloud.ply"
        written = save_processed_point_cloud(self.cloud, destination, self.source_scan)
        self.assertTrue(written.exists())

    def test_refuses_existing_file_without_overwrite(self):
        destination = self.tmp_path / "cloud.ply"
        save_processed_point_cloud(self.cloud, destination, self.source_scan)
        with self.assertRaises(PointCloudWriteError):
            save_processed_point_cloud(self.cloud, destination, self.source_scan)

    def test_overwrite_flag_allows_replacing(self):
        destination = self.tmp_path / "cloud.ply"
        save_processed_point_cloud(self.cloud, destination, self.source_scan)
        save_processed_point_cloud(self.cloud, destination, self.source_scan, overwrite=True)

    def test_refuses_directory_destination(self):
        with self.assertRaises(PointCloudWriteError):
            save_processed_point_cloud(self.cloud, self.tmp_path, self.source_scan)

    def test_original_scan_files_remain_untouched(self):
        original_bytes = self.source_scan.read_bytes()
        destination = self.tmp_path / "processed" / "cloud.ply"
        save_processed_point_cloud(self.cloud, destination, self.source_scan)
        self.assertEqual(self.source_scan.read_bytes(), original_bytes)


if __name__ == "__main__":
    unittest.main()
