"""Tests for geometry.scan_loader.

Uses only synthetic geometry generated with Open3D, so these tests do not
depend on any real scan being present. A separate test at the bottom opts in
to checking the real JOHN RICK BARRACKS export, and skips itself cleanly if
that file isn't in scans/original/ (e.g. on a machine that hasn't had it
extracted yet).
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

# backend/tests/ -> add backend/ to sys.path so `geometry` is importable
# without needing the project installed as a package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.scan_loader import GeometryType, ScanLoadError, load_scan  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REAL_SCAN_PATH = PROJECT_ROOT / "scans" / "original" / "JOHN RICK BARRACKS.obj"


def _make_synthetic_mesh() -> "o3d.geometry.TriangleMesh":
    mesh = o3d.geometry.TriangleMesh.create_box(width=1.0, height=1.0, depth=1.0)
    mesh.compute_vertex_normals()
    return mesh


def _make_synthetic_point_cloud(num_points: int = 50) -> "o3d.geometry.PointCloud":
    rng = np.random.default_rng(seed=42)
    points = rng.random((num_points, 3))
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(points)
    return cloud


class TestLoadScanBasicValidation(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_missing_file_raises(self):
        missing = self.tmp_path / "does_not_exist.obj"
        with self.assertRaises(ScanLoadError):
            load_scan(missing)

    def test_directory_path_raises(self):
        with self.assertRaises(ScanLoadError):
            load_scan(self.tmp_path)

    def test_unsupported_extension_raises(self):
        bad_file = self.tmp_path / "scan.txt"
        bad_file.write_text("not a scan")
        with self.assertRaises(ScanLoadError):
            load_scan(bad_file)

    def test_empty_file_raises(self):
        empty_obj = self.tmp_path / "empty.obj"
        empty_obj.touch()
        with self.assertRaises(ScanLoadError):
            load_scan(empty_obj)

    def test_corrupt_obj_raises(self):
        corrupt = self.tmp_path / "corrupt.obj"
        corrupt.write_text("this is not valid obj geometry\n!!! garbage !!!")
        with self.assertRaises(ScanLoadError):
            load_scan(corrupt)

    def test_corrupt_ply_missing_magic_raises(self):
        corrupt = self.tmp_path / "corrupt.ply"
        corrupt.write_text("not_ply\ngarbage data\n")
        with self.assertRaises(ScanLoadError):
            load_scan(corrupt)

    def test_truncated_ply_header_raises(self):
        truncated = self.tmp_path / "truncated.ply"
        truncated.write_text("ply\nformat ascii 1.0\nelement vertex 10\n")
        with self.assertRaises(ScanLoadError):
            load_scan(truncated)

    def test_corrupt_pcd_raises(self):
        corrupt = self.tmp_path / "corrupt.pcd"
        corrupt.write_text("garbage\nnot a pcd file\n")
        with self.assertRaises(ScanLoadError):
            load_scan(corrupt)


class TestLoadScanObjMesh(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.obj_path = self.tmp_path / "box.obj"
        o3d.io.write_triangle_mesh(str(self.obj_path), _make_synthetic_mesh())

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_loads_as_mesh(self):
        result = load_scan(self.obj_path)
        self.assertEqual(result.geometry_type, GeometryType.MESH)
        self.assertTrue(result.geometry.has_vertices())
        self.assertTrue(result.geometry.has_triangles())


class TestLoadScanPcdPointCloud(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.pcd_path = self.tmp_path / "cloud.pcd"
        o3d.io.write_point_cloud(str(self.pcd_path), _make_synthetic_point_cloud())

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_loads_as_point_cloud(self):
        result = load_scan(self.pcd_path)
        self.assertEqual(result.geometry_type, GeometryType.POINT_CLOUD)
        self.assertTrue(result.geometry.has_points())


class TestLoadScanPlyClassification(unittest.TestCase):
    """The core requirement from the project's PLY correction: a PLY mesh
    must be classified by its header's face element, not by trying
    read_point_cloud() first and getting a plausible-looking result."""

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_ply_mesh_with_faces_classified_as_mesh(self):
        ply_path = self.tmp_path / "mesh.ply"
        o3d.io.write_triangle_mesh(str(ply_path), _make_synthetic_mesh(), write_ascii=True)

        result = load_scan(ply_path)
        self.assertEqual(result.geometry_type, GeometryType.MESH)
        self.assertTrue(result.geometry.has_triangles())

    def test_ply_point_cloud_with_no_faces_classified_as_point_cloud(self):
        ply_path = self.tmp_path / "cloud.ply"
        o3d.io.write_point_cloud(str(ply_path), _make_synthetic_point_cloud(), write_ascii=True)

        result = load_scan(ply_path)
        self.assertEqual(result.geometry_type, GeometryType.POINT_CLOUD)
        self.assertTrue(result.geometry.has_points())

    def test_ply_header_face_element_declared_but_zero_count_is_point_cloud(self):
        # A PLY can declare a 'face' element with zero faces (no actual
        # topology). This should be treated as a point cloud, not a mesh.
        ply_path = self.tmp_path / "zero_faces.ply"
        ply_path.write_text(
            "ply\n"
            "format ascii 1.0\n"
            "element vertex 1\n"
            "property float x\n"
            "property float y\n"
            "property float z\n"
            "element face 0\n"
            "property list uchar int vertex_indices\n"
            "end_header\n"
            "0.0 0.0 0.0\n"
        )
        result = load_scan(ply_path)
        self.assertEqual(result.geometry_type, GeometryType.POINT_CLOUD)


class TestRealScanExport(unittest.TestCase):
    """Opt-in check against the actual JOHN RICK BARRACKS RTAB-Map export.

    Skips (not fails) if the file isn't present, so this suite still passes
    on a fresh checkout before the real scan has been extracted locally.
    """

    @unittest.skipUnless(
        REAL_SCAN_PATH.exists(), f"Real scan export not found at {REAL_SCAN_PATH}"
    )
    def test_real_obj_loads_as_mesh_with_expected_counts(self):
        result = load_scan(REAL_SCAN_PATH)
        self.assertEqual(result.geometry_type, GeometryType.MESH)
        # Triangle count matches the raw OBJ file's 140650 'f' lines exactly.
        self.assertEqual(len(result.geometry.triangles), 140650)
        # Vertex count (97451) is LOWER than the raw file's 100020 'v' lines.
        # Open3D's OBJ reader does not keep a 1:1 mapping to raw 'v' lines; it
        # appears to drop/merge some vertices during import. This is a real,
        # observed property of how Open3D parses this file, not a bug in the
        # loader -- flagged here so a future Open3D version change is caught.
        self.assertEqual(len(result.geometry.vertices), 97451)


if __name__ == "__main__":
    unittest.main()
