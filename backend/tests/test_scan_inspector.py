"""Tests for geometry.scan_inspector.

Uses deterministic synthetic geometry (known bounds, vertex/triangle/point
counts) so assertions don't depend on any real scan being present. A
separate opt-in test at the bottom checks the real JOHN RICK BARRACKS
export and skips cleanly if it isn't available locally.
"""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.scan_inspector import inspect_scan  # noqa: E402
from geometry.scan_loader import GeometryType, LoadedScan, load_scan  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REAL_SCAN_PATH = PROJECT_ROOT / "scans" / "original" / "JOHN RICK BARRACKS.obj"


def _box_loaded_scan(with_normals: bool) -> LoadedScan:
    # create_box(2, 3, 4) has known bounds: min (0,0,0), max (2,3,4).
    mesh = o3d.geometry.TriangleMesh.create_box(width=2.0, height=3.0, depth=4.0)
    if with_normals:
        mesh.compute_vertex_normals()
    return LoadedScan(path=Path("synthetic_box.obj"), geometry_type=GeometryType.MESH, geometry=mesh)


def _point_cloud_loaded_scan(with_colors: bool) -> LoadedScan:
    # Fixed, known points -> deterministic bounds: min (0,0,0), max (1,2,3).
    points = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 2.0, 3.0],
            [0.5, 1.0, 1.5],
        ]
    )
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(points)
    if with_colors:
        colors = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
        cloud.colors = o3d.utility.Vector3dVector(colors)
    return LoadedScan(
        path=Path("synthetic_cloud.ply"), geometry_type=GeometryType.POINT_CLOUD, geometry=cloud
    )


class TestInspectMesh(unittest.TestCase):
    def test_known_bounds_and_counts_without_normals(self):
        result = inspect_scan(_box_loaded_scan(with_normals=False))

        self.assertEqual(result.geometry_type, "mesh")
        self.assertEqual(result.vertex_count, 8)
        self.assertEqual(result.triangle_count, 12)
        self.assertFalse(result.has_vertex_normals)
        self.assertFalse(result.has_vertex_colors)
        self.assertFalse(result.has_triangle_uvs)
        self.assertFalse(result.has_texture_or_material)

        self.assertIsNotNone(result.bounding_box)
        self.assertEqual(result.bounding_box.min, (0.0, 0.0, 0.0))
        self.assertEqual(result.bounding_box.max, (2.0, 3.0, 4.0))
        self.assertEqual(result.bounding_box.extent, (2.0, 3.0, 4.0))
        self.assertEqual(result.coordinate_units, "unverified")

    def test_known_bounds_and_counts_with_normals(self):
        result = inspect_scan(_box_loaded_scan(with_normals=True))

        self.assertTrue(result.has_vertex_normals)
        self.assertEqual(result.vertex_count, 8)
        self.assertEqual(result.bounding_box.extent, (2.0, 3.0, 4.0))

    def test_empty_mesh_reports_no_bounding_box_and_a_warning(self):
        empty_mesh = o3d.geometry.TriangleMesh()
        loaded = LoadedScan(path=Path("empty.obj"), geometry_type=GeometryType.MESH, geometry=empty_mesh)

        result = inspect_scan(loaded)

        self.assertEqual(result.vertex_count, 0)
        self.assertEqual(result.triangle_count, 0)
        self.assertIsNone(result.bounding_box)
        self.assertTrue(any("no vertices" in w for w in result.warnings))

    def test_mesh_with_vertices_but_no_triangles_warns(self):
        mesh = o3d.geometry.TriangleMesh()
        mesh.vertices = o3d.utility.Vector3dVector(np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]))
        loaded = LoadedScan(path=Path("dangling.obj"), geometry_type=GeometryType.MESH, geometry=mesh)

        result = inspect_scan(loaded)

        self.assertEqual(result.vertex_count, 2)
        self.assertEqual(result.triangle_count, 0)
        self.assertTrue(any("no triangle/face data" in w for w in result.warnings))

    def test_bounding_box_disclaimer_present_when_bbox_reported(self):
        result = inspect_scan(_box_loaded_scan(with_normals=False))
        self.assertTrue(any("NOT a validated physical dimension" in n for n in result.notes))

    def test_obj_round_trip_without_real_texture_reports_no_texture(self):
        # Regression test: Open3D's OBJ reader inserts an empty 0x0
        # placeholder image into mesh.textures (and assigns
        # triangle_material_ids == 0) even when the file has no real
        # texture/material. has_texture_or_material must not be fooled by
        # that placeholder.
        import tempfile

        mesh = o3d.geometry.TriangleMesh.create_box(width=1.0, height=1.0, depth=1.0)
        with tempfile.TemporaryDirectory() as tmp:
            obj_path = Path(tmp) / "box.obj"
            o3d.io.write_triangle_mesh(str(obj_path), mesh)
            reloaded = o3d.io.read_triangle_mesh(str(obj_path))

        # Confirm the placeholder is actually present, so this test would
        # fail if Open3D's behavior here ever changed.
        self.assertGreater(len(reloaded.textures), 0)

        loaded = LoadedScan(path=Path("box.obj"), geometry_type=GeometryType.MESH, geometry=reloaded)
        result = inspect_scan(loaded)

        self.assertFalse(result.has_texture_or_material)
        self.assertFalse(
            any("Texture or material data is present" in w for w in result.warnings)
        )

    def test_to_dict_is_json_serializable(self):
        import json

        result = inspect_scan(_box_loaded_scan(with_normals=True))
        serialized = json.dumps(result.to_dict())
        self.assertIn('"vertex_count": 8', serialized)


class TestInspectPointCloud(unittest.TestCase):
    def test_known_bounds_and_counts_without_colors(self):
        result = inspect_scan(_point_cloud_loaded_scan(with_colors=False))

        self.assertEqual(result.geometry_type, "point_cloud")
        self.assertEqual(result.point_count, 3)
        self.assertFalse(result.has_point_colors)
        self.assertFalse(result.has_point_normals)

        self.assertIsNotNone(result.bounding_box)
        self.assertEqual(result.bounding_box.min, (0.0, 0.0, 0.0))
        self.assertEqual(result.bounding_box.max, (1.0, 2.0, 3.0))
        self.assertEqual(result.bounding_box.extent, (1.0, 2.0, 3.0))

    def test_known_bounds_and_counts_with_colors(self):
        result = inspect_scan(_point_cloud_loaded_scan(with_colors=True))

        self.assertTrue(result.has_point_colors)
        self.assertEqual(result.point_count, 3)
        self.assertEqual(result.bounding_box.extent, (1.0, 2.0, 3.0))

    def test_empty_point_cloud_reports_no_bounding_box_and_a_warning(self):
        empty_cloud = o3d.geometry.PointCloud()
        loaded = LoadedScan(
            path=Path("empty.pcd"), geometry_type=GeometryType.POINT_CLOUD, geometry=empty_cloud
        )

        result = inspect_scan(loaded)

        self.assertEqual(result.point_count, 0)
        self.assertIsNone(result.bounding_box)
        self.assertTrue(any("no points" in w for w in result.warnings))


class TestInspectionPreservesSourceGeometry(unittest.TestCase):
    """inspect_scan must never recenter, scale, rotate, simplify, or
    otherwise mutate the geometry it inspects."""

    def test_mesh_vertices_unchanged_after_inspection(self):
        loaded = _box_loaded_scan(with_normals=False)
        before = copy.deepcopy(np.asarray(loaded.geometry.vertices))

        inspect_scan(loaded)

        after = np.asarray(loaded.geometry.vertices)
        np.testing.assert_array_equal(before, after)

    def test_point_cloud_points_unchanged_after_inspection(self):
        loaded = _point_cloud_loaded_scan(with_colors=True)
        before = copy.deepcopy(np.asarray(loaded.geometry.points))

        inspect_scan(loaded)

        after = np.asarray(loaded.geometry.points)
        np.testing.assert_array_equal(before, after)


class TestInspectRealScanExport(unittest.TestCase):
    """Opt-in integration check: load_scan() -> inspect_scan() on the real
    JOHN RICK BARRACKS export. Skips cleanly if the file isn't present."""

    @unittest.skipUnless(
        REAL_SCAN_PATH.exists(), f"Real scan export not found at {REAL_SCAN_PATH}"
    )
    def test_real_obj_inspection(self):
        loaded = load_scan(REAL_SCAN_PATH)
        before = copy.deepcopy(np.asarray(loaded.geometry.vertices))

        result = inspect_scan(loaded)

        self.assertEqual(result.geometry_type, "mesh")
        self.assertEqual(result.vertex_count, 97451)
        self.assertEqual(result.triangle_count, 140650)
        self.assertTrue(result.has_vertex_normals)
        self.assertTrue(result.has_triangle_uvs)
        self.assertTrue(result.has_texture_or_material)
        self.assertIsNotNone(result.bounding_box)
        self.assertEqual(result.warnings, [])

        after = np.asarray(loaded.geometry.vertices)
        np.testing.assert_array_equal(before, after)


if __name__ == "__main__":
    unittest.main()
