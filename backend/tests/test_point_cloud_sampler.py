"""Tests for geometry.point_cloud_sampler.

Uses synthetic geometry generated with Open3D for all exact-value
assertions, so these do not depend on any real scan being present. A
separate opt-in suite at the bottom checks sampling against the real JOHN
RICK BARRACKS export and skips itself cleanly if that file isn't in
scans/original/.

Per the Stage 2A requirements, sampled bounding boxes are NEVER asserted
equal to the source mesh's bounds (sampling is a discrete approximation,
not a bounds-preserving operation) -- instead tests check that every
sampled point lies within the source mesh's axis-aligned bounds, with a
small numerical tolerance.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

# backend/tests/ -> add backend/ to sys.path so `geometry` is importable
# without needing the project installed as a package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.point_cloud_sampler import (  # noqa: E402
    PointCloudSamplingError,
    SamplingMethod,
    sample_mesh_to_point_cloud,
)
from geometry.scan_loader import GeometryType, load_scan  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REAL_SCAN_PATH = PROJECT_ROOT / "scans" / "original" / "JOHN RICK BARRACKS.obj"

_BOUNDS_TOLERANCE = 1e-6


def _make_plain_box() -> "o3d.geometry.TriangleMesh":
    """A box with no vertex colors, no vertex normals, no UVs."""
    return o3d.geometry.TriangleMesh.create_box(width=2.0, height=1.0, depth=0.5)


def _make_colored_box() -> "o3d.geometry.TriangleMesh":
    mesh = o3d.geometry.TriangleMesh.create_box(width=2.0, height=1.0, depth=0.5)
    mesh.compute_vertex_normals()
    mesh.paint_uniform_color([0.2, 0.6, 0.8])
    return mesh


def _make_zero_area_mesh() -> "o3d.geometry.TriangleMesh":
    """A single degenerate (zero-area, all-coincident) triangle."""
    mesh = o3d.geometry.TriangleMesh()
    mesh.vertices = o3d.utility.Vector3dVector(
        np.array([[1.0, 1.0, 1.0], [1.0, 1.0, 1.0], [1.0, 1.0, 1.0]])
    )
    mesh.triangles = o3d.utility.Vector3iVector(np.array([[0, 1, 2]], dtype=np.int32))
    return mesh


def _points_within_bounds(points: np.ndarray, min_bound, max_bound, tol: float = _BOUNDS_TOLERANCE) -> bool:
    min_bound = np.asarray(min_bound) - tol
    max_bound = np.asarray(max_bound) + tol
    return bool(np.all(points >= min_bound) and np.all(points <= max_bound))


class TestInputValidation(unittest.TestCase):
    def setUp(self):
        self.mesh = _make_plain_box()

    def test_wrong_type_raises(self):
        with self.assertRaises(PointCloudSamplingError):
            sample_mesh_to_point_cloud("not a mesh", 100)

    def test_point_cloud_instead_of_mesh_raises(self):
        cloud = o3d.geometry.PointCloud()
        cloud.points = o3d.utility.Vector3dVector(np.zeros((5, 3)))
        with self.assertRaises(PointCloudSamplingError):
            sample_mesh_to_point_cloud(cloud, 100)

    def test_unsupported_method_raises(self):
        with self.assertRaises(PointCloudSamplingError):
            sample_mesh_to_point_cloud(self.mesh, 100, method="nearest_neighbor")

    def test_zero_points_raises(self):
        with self.assertRaises(PointCloudSamplingError):
            sample_mesh_to_point_cloud(self.mesh, 0)

    def test_negative_points_raises(self):
        with self.assertRaises(PointCloudSamplingError):
            sample_mesh_to_point_cloud(self.mesh, -10)

    def test_non_int_points_raises(self):
        with self.assertRaises(PointCloudSamplingError):
            sample_mesh_to_point_cloud(self.mesh, 100.5)

    def test_bool_points_raises(self):
        # bool is a subclass of int in Python; must not be silently accepted.
        with self.assertRaises(PointCloudSamplingError):
            sample_mesh_to_point_cloud(self.mesh, True)

    def test_empty_mesh_no_vertices_raises(self):
        empty_mesh = o3d.geometry.TriangleMesh()
        with self.assertRaises(PointCloudSamplingError):
            sample_mesh_to_point_cloud(empty_mesh, 100)

    def test_vertices_but_no_triangles_raises(self):
        point_soup = o3d.geometry.TriangleMesh()
        point_soup.vertices = o3d.utility.Vector3dVector(
            np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]])
        )
        with self.assertRaises(PointCloudSamplingError):
            sample_mesh_to_point_cloud(point_soup, 100)

    def test_accepts_sampling_method_enum(self):
        # method may be passed as the SamplingMethod enum, not just its str value.
        result = sample_mesh_to_point_cloud(self.mesh, 50, method=SamplingMethod.UNIFORM)
        self.assertEqual(result.method, "uniform")


class TestDegenerateGeometry(unittest.TestCase):
    def test_zero_area_triangle_does_not_crash(self):
        # A degenerate (zero-area) triangle is not rejected outright by
        # Open3D's sampler -- it succeeds and produces the single
        # coincident point repeated. Documented here as observed behavior,
        # not assumed: no exception, finite coordinates, every sampled
        # point equal to the triangle's single position.
        mesh = _make_zero_area_mesh()
        result = sample_mesh_to_point_cloud(mesh, 20)
        points = np.asarray(result.point_cloud.points)
        self.assertEqual(len(points), 20)
        self.assertTrue(np.isfinite(points).all())
        np.testing.assert_allclose(points, np.full((20, 3), 1.0))


class TestUniformSamplingOnPlainBox(unittest.TestCase):
    """Box with no vertex colors, no vertex normals, no UVs/texture."""

    def setUp(self):
        self.mesh = _make_plain_box()
        self.min_bound = self.mesh.get_min_bound()
        self.max_bound = self.mesh.get_max_bound()

    def test_returns_requested_point_count(self):
        result = sample_mesh_to_point_cloud(self.mesh, 500, method="uniform")
        self.assertEqual(result.requested_points, 500)
        self.assertEqual(result.sampled_point_count, 500)
        self.assertEqual(len(result.point_cloud.points), 500)

    def test_points_lie_within_source_mesh_bounds(self):
        result = sample_mesh_to_point_cloud(self.mesh, 500, method="uniform")
        points = np.asarray(result.point_cloud.points)
        self.assertTrue(_points_within_bounds(points, self.min_bound, self.max_bound))

    def test_no_color_no_texture_reports_no_color_and_warns(self):
        result = sample_mesh_to_point_cloud(self.mesh, 200, method="uniform")
        self.assertFalse(result.source_had_vertex_colors)
        self.assertFalse(result.source_had_texture_image)
        self.assertFalse(result.colors_carried_over)
        self.assertTrue(any("no color information" in w for w in result.warnings))

    def test_no_normals_on_source_means_none_on_sample_no_spurious_warning(self):
        result = sample_mesh_to_point_cloud(self.mesh, 200, method="uniform")
        self.assertFalse(result.source_had_vertex_normals)
        self.assertFalse(result.normals_carried_over)
        self.assertFalse(any("normals" in w for w in result.warnings))


class TestPoissonDiskSamplingOnPlainBox(unittest.TestCase):
    def setUp(self):
        self.mesh = _make_plain_box()
        self.min_bound = self.mesh.get_min_bound()
        self.max_bound = self.mesh.get_max_bound()

    def test_returns_requested_point_count(self):
        result = sample_mesh_to_point_cloud(self.mesh, 300, method="poisson_disk")
        self.assertEqual(result.sampled_point_count, 300)

    def test_points_lie_within_source_mesh_bounds(self):
        result = sample_mesh_to_point_cloud(self.mesh, 300, method="poisson_disk")
        points = np.asarray(result.point_cloud.points)
        self.assertTrue(_points_within_bounds(points, self.min_bound, self.max_bound))


class TestColorAndNormalCarryOverOnColoredBox(unittest.TestCase):
    """Box WITH vertex colors and vertex normals (still no UVs/texture).
    Verifies Open3D's actual, empirically-observed behavior: per-vertex
    attributes carry onto sampled points; this must not be assumed without
    checking the sample itself."""

    def setUp(self):
        self.mesh = _make_colored_box()

    def test_vertex_colors_carry_over_for_uniform(self):
        result = sample_mesh_to_point_cloud(self.mesh, 200, method="uniform")
        self.assertTrue(result.source_had_vertex_colors)
        self.assertTrue(result.colors_carried_over)
        self.assertTrue(result.point_cloud.has_colors())
        colors = np.asarray(result.point_cloud.colors)
        np.testing.assert_allclose(colors[0], [0.2, 0.6, 0.8], atol=1e-6)

    def test_vertex_colors_carry_over_for_poisson_disk(self):
        result = sample_mesh_to_point_cloud(self.mesh, 200, method="poisson_disk")
        self.assertTrue(result.colors_carried_over)

    def test_vertex_normals_carry_over(self):
        result = sample_mesh_to_point_cloud(self.mesh, 200, method="uniform")
        self.assertTrue(result.source_had_vertex_normals)
        self.assertTrue(result.normals_carried_over)
        self.assertTrue(result.point_cloud.has_normals())

    def test_no_warnings_when_colors_and_normals_both_carry_over(self):
        result = sample_mesh_to_point_cloud(self.mesh, 200, method="uniform")
        self.assertEqual(result.warnings, [])


class TestUvTextureColorDoesNotCarryOver(unittest.TestCase):
    """A mesh with UVs declared but (by construction here) no vertex
    colors and no real texture image still must not claim any color
    carried over, and must warn when UVs are present but colorless."""

    def setUp(self):
        self.mesh = _make_plain_box()
        # Assign placeholder UVs (3 per triangle) without any texture image,
        # to exercise the has_triangle_uvs()==True / no-texture-image path.
        num_uvs = len(self.mesh.triangles) * 3
        self.mesh.triangle_uvs = o3d.utility.Vector2dVector(np.zeros((num_uvs, 2)))

    def test_uvs_without_texture_image_still_reports_no_color(self):
        result = sample_mesh_to_point_cloud(self.mesh, 150, method="uniform")
        self.assertTrue(result.source_had_triangle_uvs)
        self.assertFalse(result.source_had_texture_image)
        self.assertFalse(result.colors_carried_over)


class TestPreservesOriginalMesh(unittest.TestCase):
    """Proof, not just a docstring claim, that sampling never mutates the
    input mesh: snapshot every relevant attribute before and after."""

    def test_uniform_sampling_does_not_mutate_mesh(self):
        mesh = _make_colored_box()
        vertices_before = np.asarray(mesh.vertices).copy()
        triangles_before = np.asarray(mesh.triangles).copy()
        colors_before = np.asarray(mesh.vertex_colors).copy()
        normals_before = np.asarray(mesh.vertex_normals).copy()

        sample_mesh_to_point_cloud(mesh, 200, method="uniform")

        np.testing.assert_array_equal(np.asarray(mesh.vertices), vertices_before)
        np.testing.assert_array_equal(np.asarray(mesh.triangles), triangles_before)
        np.testing.assert_array_equal(np.asarray(mesh.vertex_colors), colors_before)
        np.testing.assert_array_equal(np.asarray(mesh.vertex_normals), normals_before)

    def test_poisson_disk_sampling_does_not_mutate_mesh(self):
        mesh = _make_colored_box()
        vertices_before = np.asarray(mesh.vertices).copy()
        triangles_before = np.asarray(mesh.triangles).copy()

        sample_mesh_to_point_cloud(mesh, 200, method="poisson_disk")

        np.testing.assert_array_equal(np.asarray(mesh.vertices), vertices_before)
        np.testing.assert_array_equal(np.asarray(mesh.triangles), triangles_before)

    def test_uvs_and_textures_untouched(self):
        mesh = _make_plain_box()
        num_uvs = len(mesh.triangles) * 3
        mesh.triangle_uvs = o3d.utility.Vector2dVector(np.random.default_rng(1).random((num_uvs, 2)))
        uvs_before = np.asarray(mesh.triangle_uvs).copy()
        material_ids_before = list(mesh.triangle_material_ids)

        sample_mesh_to_point_cloud(mesh, 100, method="uniform")

        np.testing.assert_array_equal(np.asarray(mesh.triangle_uvs), uvs_before)
        self.assertEqual(list(mesh.triangle_material_ids), material_ids_before)


class TestRealScanExport(unittest.TestCase):
    """Opt-in check against the actual JOHN RICK BARRACKS RTAB-Map export.

    Skips (not fails) if the file isn't present. Uses a modest point count
    so this stays fast and generates nothing on disk (sampling result is
    only held in memory for the duration of the test).
    """

    @unittest.skipUnless(
        REAL_SCAN_PATH.exists(), f"Real scan export not found at {REAL_SCAN_PATH}"
    )
    def test_real_scan_samples_without_color_but_with_normals(self):
        loaded = load_scan(REAL_SCAN_PATH)
        self.assertEqual(loaded.geometry_type, GeometryType.MESH)
        mesh = loaded.geometry

        result = sample_mesh_to_point_cloud(mesh, 2000, method="uniform")

        self.assertEqual(result.sampled_point_count, 2000)
        # The real export is UV+texture mapped with no vertex colors --
        # confirmed by direct investigation against this exact file.
        self.assertTrue(result.source_had_triangle_uvs)
        self.assertTrue(result.source_had_texture_image)
        self.assertFalse(result.source_had_vertex_colors)
        self.assertFalse(result.colors_carried_over)
        self.assertTrue(any("texture" in w.lower() for w in result.warnings))

        # The real export does carry vertex normals.
        self.assertTrue(result.source_had_vertex_normals)
        self.assertTrue(result.normals_carried_over)

        points = np.asarray(result.point_cloud.points)
        self.assertTrue(
            _points_within_bounds(points, mesh.get_min_bound(), mesh.get_max_bound())
        )

    @unittest.skipUnless(
        REAL_SCAN_PATH.exists(), f"Real scan export not found at {REAL_SCAN_PATH}"
    )
    def test_real_scan_original_mesh_untouched_after_sampling(self):
        loaded = load_scan(REAL_SCAN_PATH)
        mesh = loaded.geometry
        vertex_count_before = len(mesh.vertices)
        triangle_count_before = len(mesh.triangles)

        sample_mesh_to_point_cloud(mesh, 2000, method="uniform")

        self.assertEqual(len(mesh.vertices), vertex_count_before)
        self.assertEqual(len(mesh.triangles), triangle_count_before)


if __name__ == "__main__":
    unittest.main()
