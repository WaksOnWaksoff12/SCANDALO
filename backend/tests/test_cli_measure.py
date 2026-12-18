"""Tests for cli_measure.py.

Most tests invoke the CLI as a real subprocess (matching actual usage,
same convention as test_cli_detect_planes.py) against small synthetic
point clouds and hand-built plane-report/plane-cloud fixture files. One
test imports the module directly and monkeypatches Open3D's
visualization call so --visualize can be exercised without opening a
real GUI window (same pattern as test_cli_detect_planes.py); the actual
visual check is manual. A separate opt-in suite at the bottom runs
against the real Virgin 2/3 output
(scans/processed/barracks_cloud.ply + barracks_planes.json +
barracks_planes/plane_00.ply).
"""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CLI_PATH = PROJECT_ROOT / "backend" / "cli_measure.py"
PYTHON = PROJECT_ROOT / ".venv312" / "Scripts" / "python.exe"

REAL_PROCESSED_CLOUD_PATH = PROJECT_ROOT / "scans" / "processed" / "barracks_cloud.ply"
REAL_PLANE_REPORT_PATH = PROJECT_ROOT / "scans" / "processed" / "barracks_planes.json"
REAL_PLANE_00_PATH = PROJECT_ROOT / "scans" / "processed" / "barracks_planes" / "plane_00.ply"

EXIT_OK = 0
EXIT_LOAD_ERROR = 1
EXIT_ENDPOINT_ERROR = 2
EXIT_SNAP_ERROR = 3
EXIT_REPORT_ERROR = 4


def run_cli(args):
    cmd = [str(PYTHON), str(CLI_PATH)] + [str(a) for a in args]
    return subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=120)


def _write_flat_plane_ply(path: Path, z: float = 5.0, n: int = 300, seed: int = 3, extent: float = 2.0):
    rng = np.random.default_rng(seed)
    xy = rng.uniform(-extent, extent, size=(n, 2))
    points = np.column_stack([xy, np.full(n, z)])
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(points)
    o3d.io.write_point_cloud(str(path), cloud)
    return points


def _centroid_and_extent(points) -> tuple:
    """The exact centroid/extent verify_plane_correspondence() itself
    would derive from these points -- used so report fixtures pass the
    centroid/extent consistency checks honestly rather than by luck."""
    points = np.asarray(points, dtype=float)
    centroid = tuple(float(v) for v in points.mean(axis=0))
    extent = tuple(float(v) for v in (points.max(axis=0) - points.min(axis=0)))
    return centroid, extent


def _write_plane_report_json(
    path: Path,
    source_path: str,
    plane_index: int,
    inlier_count: int,
    normal,
    centroid=None,
    extent=None,
    rms_residual: float = 0.001,
    max_abs_residual: float = 0.003,
):
    if centroid is None:
        centroid = (0.0, 0.0, 5.0)
    if extent is None:
        extent = (4.0, 4.0, 0.0)
    report = {
        "metadata": {"source_path": source_path, "coordinate_units": "unverified"},
        "parameters": {"distance_threshold": 0.02},
        "planes": [
            {
                "plane_index": plane_index,
                "normal": list(normal),
                "centroid": list(centroid),
                "extent": list(extent),
                "bounding_box_min": [-2.0, -2.0, 5.0],
                "bounding_box_max": [2.0, 2.0, 5.0],
                "inlier_count": inlier_count,
                "inlier_fraction_of_original": 1.0,
                "rms_residual": rms_residual,
                "max_abs_residual": max_abs_residual,
                "classification": "unclassified (no orientation reference supplied)",
                "classification_evidence": {},
                "warnings": [],
            }
        ],
        "summary": {"plane_count": 1},
        "notes": [],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f)


def _write_two_point_ply(path: Path, points):
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(np.asarray(points, dtype=float))
    o3d.io.write_point_cloud(str(path), cloud)


def _write_synthetic_box_obj(path: Path):
    mesh = o3d.geometry.TriangleMesh.create_box(width=1.0, height=1.0, depth=1.0)
    mesh.compute_vertex_normals()
    o3d.io.write_triangle_mesh(str(path), mesh)


class TestBasicMeasurement(unittest.TestCase):
    def test_measure_by_index_succeeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud_path = Path(tmp) / "cloud.ply"
            _write_two_point_ply(cloud_path, [[0.0, 0.0, 0.0], [3.0, 4.0, 0.0]])
            result = run_cli([cloud_path, "--point-a-index", "0", "--point-b-index", "1"])
            self.assertEqual(result.returncode, EXIT_OK, result.stderr)
            self.assertIn("Distance: 5", result.stdout)

    def test_measure_by_coordinate_succeeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud_path = Path(tmp) / "cloud.ply"
            _write_two_point_ply(cloud_path, [[0.0, 0.0, 0.0], [3.0, 4.0, 0.0]])
            result = run_cli(
                [cloud_path, "--point-a-coordinate", "0,0,0", "--point-b-coordinate", "3,4,0"]
            )
            self.assertEqual(result.returncode, EXIT_OK, result.stderr)
            self.assertIn("Distance: 5", result.stdout)

    def test_zero_distance_warning_appears(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud_path = Path(tmp) / "cloud.ply"
            _write_two_point_ply(cloud_path, [[1.0, 1.0, 1.0]])
            result = run_cli([cloud_path, "--point-a-index", "0", "--point-b-index", "0"])
            self.assertEqual(result.returncode, EXIT_OK, result.stderr)
            self.assertIn("exactly zero", result.stdout)

    def test_missing_file_errors(self):
        result = run_cli(["does_not_exist.ply", "--point-a-index", "0", "--point-b-index", "1"])
        self.assertEqual(result.returncode, EXIT_LOAD_ERROR)
        self.assertIn("Error", result.stderr)

    def test_mesh_input_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj_path = Path(tmp) / "box.obj"
            _write_synthetic_box_obj(obj_path)
            result = run_cli([obj_path, "--point-a-index", "0", "--point-b-index", "1"])
            self.assertEqual(result.returncode, EXIT_LOAD_ERROR)
            self.assertIn("point-cloud inputs only", result.stderr)

    def test_out_of_range_index_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud_path = Path(tmp) / "cloud.ply"
            _write_two_point_ply(cloud_path, [[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]])
            result = run_cli([cloud_path, "--point-a-index", "99", "--point-b-index", "1"])
            self.assertEqual(result.returncode, EXIT_ENDPOINT_ERROR)

    def test_malformed_coordinate_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud_path = Path(tmp) / "cloud.ply"
            _write_two_point_ply(cloud_path, [[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]])
            result = run_cli([cloud_path, "--point-a-coordinate", "1,2", "--point-b-index", "1"])
            self.assertEqual(result.returncode, EXIT_ENDPOINT_ERROR)

    def test_missing_required_argument_exits_nonzero(self):
        result = run_cli(["does_not_exist.ply"])
        self.assertNotEqual(result.returncode, EXIT_OK)

    def test_both_index_and_coordinate_for_same_point_rejected_by_argparse(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud_path = Path(tmp) / "cloud.ply"
            _write_two_point_ply(cloud_path, [[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]])
            result = run_cli(
                [cloud_path, "--point-a-index", "0", "--point-a-coordinate", "1,1,1", "--point-b-index", "1"]
            )
            self.assertNotEqual(result.returncode, EXIT_OK)


class TestReportWriting(unittest.TestCase):
    def test_writes_report_and_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud_path = Path(tmp) / "cloud.ply"
            _write_two_point_ply(cloud_path, [[0.0, 0.0, 0.0], [3.0, 4.0, 0.0]])
            report_path = Path(tmp) / "measurement.json"
            result = run_cli(
                [
                    cloud_path, "--point-a-index", "0", "--point-b-index", "1",
                    "--report", report_path,
                ]
            )
            self.assertEqual(result.returncode, EXIT_OK, result.stderr)
            self.assertTrue(report_path.exists())
            with open(report_path, encoding="utf-8") as f:
                data = json.load(f)
            self.assertEqual(data["measurement"]["distance"], 5.0)

    def test_refuses_overwrite_without_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud_path = Path(tmp) / "cloud.ply"
            _write_two_point_ply(cloud_path, [[0.0, 0.0, 0.0], [3.0, 4.0, 0.0]])
            report_path = Path(tmp) / "measurement.json"
            run_cli([cloud_path, "--point-a-index", "0", "--point-b-index", "1", "--report", report_path])
            result = run_cli(
                [cloud_path, "--point-a-index", "0", "--point-b-index", "1", "--report", report_path]
            )
            self.assertEqual(result.returncode, EXIT_REPORT_ERROR)

    def test_overwrite_flag_allows_replace(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud_path = Path(tmp) / "cloud.ply"
            _write_two_point_ply(cloud_path, [[0.0, 0.0, 0.0], [3.0, 4.0, 0.0]])
            report_path = Path(tmp) / "measurement.json"
            run_cli([cloud_path, "--point-a-index", "0", "--point-b-index", "1", "--report", report_path])
            result = run_cli(
                [
                    cloud_path, "--point-a-index", "0", "--point-b-index", "1",
                    "--report", report_path, "--overwrite-report",
                ]
            )
            self.assertEqual(result.returncode, EXIT_OK, result.stderr)

    def test_refuses_scans_original_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud_path = Path(tmp) / "cloud.ply"
            _write_two_point_ply(cloud_path, [[0.0, 0.0, 0.0], [3.0, 4.0, 0.0]])
            report_path = Path(tmp) / "scans" / "original" / "measurement.json"
            result = run_cli(
                [cloud_path, "--point-a-index", "0", "--point-b-index", "1", "--report", report_path]
            )
            self.assertEqual(result.returncode, EXIT_REPORT_ERROR)


class TestPlaneSnapping(unittest.TestCase):
    def test_incomplete_snap_flags_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud_path = Path(tmp) / "cloud.ply"
            _write_flat_plane_ply(cloud_path)
            result = run_cli(
                [
                    cloud_path, "--point-a-index", "0", "--point-b-index", "1",
                    "--snap-a-plane-report", "whatever.json",
                ]
            )
            self.assertEqual(result.returncode, EXIT_ENDPOINT_ERROR)

    def test_valid_projected_snap_succeeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            points = _write_flat_plane_ply(Path(tmp) / "scene.ply")
            scene_path = Path(tmp) / "scene.ply"
            plane_cloud_path = Path(tmp) / "plane_00.ply"
            _write_two_point_ply(plane_cloud_path, points)
            report_path = Path(tmp) / "report.json"
            centroid, extent = _centroid_and_extent(points)
            _write_plane_report_json(
                report_path, str(scene_path), 0, len(points), normal=(0.0, 0.0, 1.0),
                centroid=centroid, extent=extent,
            )

            result = run_cli(
                [
                    scene_path,
                    "--point-a-coordinate", "0,0,100",
                    "--point-b-index", "0",
                    "--snap-a-plane-report", report_path,
                    "--snap-a-plane-cloud", plane_cloud_path,
                    "--snap-a-plane-index", "0",
                    "--snap-a-mode", "projected",
                ]
            )
            self.assertEqual(result.returncode, EXIT_OK, result.stderr)
            self.assertIn("projected", result.stdout)
            self.assertIn("plane 0", result.stdout)

    def test_valid_nearest_snap_succeeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            points = _write_flat_plane_ply(Path(tmp) / "scene.ply")
            scene_path = Path(tmp) / "scene.ply"
            plane_cloud_path = Path(tmp) / "plane_00.ply"
            _write_two_point_ply(plane_cloud_path, points)
            report_path = Path(tmp) / "report.json"
            centroid, extent = _centroid_and_extent(points)
            _write_plane_report_json(
                report_path, str(scene_path), 0, len(points), normal=(0.0, 0.0, 1.0),
                centroid=centroid, extent=extent,
            )

            result = run_cli(
                [
                    scene_path,
                    "--point-a-coordinate", "0,0,100",
                    "--point-b-index", "0",
                    "--snap-a-plane-report", report_path,
                    "--snap-a-plane-cloud", plane_cloud_path,
                    "--snap-a-plane-index", "0",
                    "--snap-a-mode", "nearest",
                ]
            )
            self.assertEqual(result.returncode, EXIT_OK, result.stderr)
            self.assertIn("nearest", result.stdout)
            self.assertIn("observed_point", result.stdout)

    def test_source_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            points = _write_flat_plane_ply(Path(tmp) / "scene.ply")
            scene_path = Path(tmp) / "scene.ply"
            plane_cloud_path = Path(tmp) / "plane_00.ply"
            _write_two_point_ply(plane_cloud_path, points)
            report_path = Path(tmp) / "report.json"
            _write_plane_report_json(
                report_path, "a/completely/different/source.ply", 0, len(points), normal=(0.0, 0.0, 1.0)
            )

            result = run_cli(
                [
                    scene_path,
                    "--point-a-coordinate", "0,0,100",
                    "--point-b-index", "0",
                    "--snap-a-plane-report", report_path,
                    "--snap-a-plane-cloud", plane_cloud_path,
                    "--snap-a-plane-index", "0",
                    "--snap-a-mode", "projected",
                ]
            )
            self.assertEqual(result.returncode, EXIT_SNAP_ERROR)

    def test_inlier_count_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            points = _write_flat_plane_ply(Path(tmp) / "scene.ply")
            scene_path = Path(tmp) / "scene.ply"
            plane_cloud_path = Path(tmp) / "plane_00.ply"
            _write_two_point_ply(plane_cloud_path, points)
            report_path = Path(tmp) / "report.json"
            _write_plane_report_json(
                report_path, str(scene_path), 0, len(points) + 100, normal=(0.0, 0.0, 1.0)
            )

            result = run_cli(
                [
                    scene_path,
                    "--point-a-coordinate", "0,0,100",
                    "--point-b-index", "0",
                    "--snap-a-plane-report", report_path,
                    "--snap-a-plane-cloud", plane_cloud_path,
                    "--snap-a-plane-index", "0",
                    "--snap-a-mode", "projected",
                ]
            )
            self.assertEqual(result.returncode, EXIT_SNAP_ERROR)

    def test_normal_angle_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            points = _write_flat_plane_ply(Path(tmp) / "scene.ply")
            scene_path = Path(tmp) / "scene.ply"
            plane_cloud_path = Path(tmp) / "plane_00.ply"
            _write_two_point_ply(plane_cloud_path, points)
            report_path = Path(tmp) / "report.json"
            _write_plane_report_json(
                report_path, str(scene_path), 0, len(points), normal=(1.0, 0.0, 0.0)
            )

            result = run_cli(
                [
                    scene_path,
                    "--point-a-coordinate", "0,0,100",
                    "--point-b-index", "0",
                    "--snap-a-plane-report", report_path,
                    "--snap-a-plane-cloud", plane_cloud_path,
                    "--snap-a-plane-index", "0",
                    "--snap-a-mode", "projected",
                ]
            )
            self.assertEqual(result.returncode, EXIT_SNAP_ERROR)


class _FakeVisualizer:
    """Stands in for o3d.visualization.Visualizer during automated tests:
    records added geometries and the registered animation callback, but
    create_window/run/destroy_window are no-ops, so no real GUI window
    ever opens. run() instead invokes the registered callback a few
    times itself (as the real event loop would, once per rendered
    frame) against a fixed, fake camera pose, so the callback's own
    logic is still exercised -- just without a live window to view it
    in, which is what the real camera-facing behavior genuinely needs a
    human to confirm (see _enable_camera_facing_label()'s docstring)."""

    def __init__(self):
        self.added_geometries = []
        self.animation_callback = None
        self.update_geometry_calls = []
        self.window_created = False

    def create_window(self, **kwargs):
        self.window_created = True

    def add_geometry(self, geometry):
        self.added_geometries.append(geometry)

    def register_animation_callback(self, callback):
        self.animation_callback = callback

    def get_view_control(self):
        return self

    def convert_to_pinhole_camera_parameters(self):
        class _Params:
            extrinsic = np.array(
                [[1.0, 0.0, 0.0, 0.0], [0.0, -1.0, 0.0, 0.0], [0.0, 0.0, -1.0, 5.0], [0.0, 0.0, 0.0, 1.0]]
            )

        return _Params()

    def update_geometry(self, geometry):
        self.update_geometry_calls.append(geometry)

    def run(self):
        if self.animation_callback is not None:
            for _ in range(3):
                self.animation_callback(self)

    def destroy_window(self):
        pass


class TestCliVisualizeFlagRouting(unittest.TestCase):
    """--visualize must open a viewer and register the camera-facing
    label callback. Open3D's own Visualizer is monkeypatched with
    _FakeVisualizer so no GUI window actually opens during automated
    tests."""

    def test_visualize_flag_opens_viewer_and_registers_label_callback(self):
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        import cli_measure

        importlib.reload(cli_measure)

        fake_visualizers = []
        original = cli_measure.o3d.visualization.Visualizer

        def _fake_factory():
            fake = _FakeVisualizer()
            fake_visualizers.append(fake)
            return fake

        cli_measure.o3d.visualization.Visualizer = _fake_factory
        try:
            with tempfile.TemporaryDirectory() as tmp:
                cloud_path = Path(tmp) / "cloud.ply"
                _write_two_point_ply(cloud_path, [[0.0, 0.0, 0.0], [3.0, 4.0, 0.0]])
                exit_code = cli_measure.run(
                    [str(cloud_path), "--point-a-index", "0", "--point-b-index", "1", "--visualize"]
                )
        finally:
            cli_measure.o3d.visualization.Visualizer = original

        self.assertEqual(exit_code, cli_measure.EXIT_OK)
        self.assertEqual(len(fake_visualizers), 1)
        fake = fake_visualizers[0]
        self.assertTrue(fake.window_created)
        # background + sphere_a + sphere_b + cylinder + card + text.
        self.assertEqual(len(fake.added_geometries), 6)
        self.assertIsNotNone(fake.animation_callback)
        # run() invoked the callback (via the fake event loop above) at
        # least once without raising, and it updated both the card and
        # text geometries each time it successfully computed a new
        # camera-facing orientation.
        self.assertGreater(len(fake.update_geometry_calls), 0)

    def test_visualization_geometries_do_not_mutate_cloud(self):
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        import cli_measure
        from measurements.measurement_point import point_from_coordinate

        importlib.reload(cli_measure)

        cloud = o3d.geometry.PointCloud()
        cloud.points = o3d.utility.Vector3dVector(np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]))
        before = np.asarray(cloud.points).copy()
        point_a = point_from_coordinate((0.0, 0.0, 0.0), "a")
        point_b = point_from_coordinate((1.0, 1.0, 1.0), "b")
        geometries = cli_measure.build_measurement_visualization_geometries(
            cloud, point_a, point_b, 1.7320508075688772, "unverified"
        )
        # background + sphere_a + sphere_b + cylinder + card + text.
        self.assertEqual(len(geometries), 6)
        np.testing.assert_array_equal(before, np.asarray(cloud.points))
        self.assertEqual(point_a.coordinate, (0.0, 0.0, 0.0))
        self.assertEqual(point_b.coordinate, (1.0, 1.0, 1.0))

    def test_cylinder_present_for_nonzero_length_segment(self):
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        import cli_measure
        from measurements.measurement_point import point_from_coordinate

        importlib.reload(cli_measure)

        cloud = o3d.geometry.PointCloud()
        cloud.points = o3d.utility.Vector3dVector(np.array([[0.0, 0.0, 0.0], [3.0, 4.0, 0.0]]))
        point_a = point_from_coordinate((0.0, 0.0, 0.0), "a")
        point_b = point_from_coordinate((3.0, 4.0, 0.0), "b")
        geometries = cli_measure.build_measurement_visualization_geometries(
            cloud, point_a, point_b, 5.0, "unverified"
        )
        mesh_vertex_counts = sorted(
            len(g.vertices) for g in geometries if isinstance(g, o3d.geometry.TriangleMesh)
        )
        # Two spheres (same vertex count as each other), one cylinder, one
        # backing card, one text-label mesh -- five distinct TriangleMesh
        # geometries.
        self.assertEqual(len(mesh_vertex_counts), 5)
        self.assertNotIsInstance(geometries[0], o3d.geometry.TriangleMesh)

    def test_zero_length_segment_omits_cylinder_but_keeps_markers_and_label(self):
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        import cli_measure
        from measurements.measurement_point import point_from_coordinate

        importlib.reload(cli_measure)

        cloud = o3d.geometry.PointCloud()
        cloud.points = o3d.utility.Vector3dVector(np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]))
        same_point = point_from_coordinate((0.5, 0.5, 0.5), "a")
        geometries = cli_measure.build_measurement_visualization_geometries(
            cloud, same_point, same_point, 0.0, "unverified"
        )
        # background + sphere_a + sphere_b + card + text (no cylinder).
        self.assertEqual(len(geometries), 5)

    def test_label_color_contrasts_with_default_white_background(self):
        # Fixed after a visibility review: Open3D's legacy viewer defaults
        # its background to pure white -- a white label was invisible by
        # construction. The label color must not be white (or any other
        # color equal to the viewer's default background).
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        import cli_measure

        importlib.reload(cli_measure)

        default_background = o3d.visualization.RenderOption().background_color
        self.assertNotEqual(tuple(cli_measure._LABEL_COLOR), tuple(default_background))

        cloud = o3d.geometry.PointCloud()
        cloud.points = o3d.utility.Vector3dVector(np.array([[0.0, 0.0, 0.0], [3.0, 4.0, 0.0]]))
        from measurements.measurement_point import point_from_coordinate

        point_a = point_from_coordinate((0.0, 0.0, 0.0), "a")
        point_b = point_from_coordinate((3.0, 4.0, 0.0), "b")
        geometries = cli_measure.build_measurement_visualization_geometries(
            cloud, point_a, point_b, 5.0, "unverified"
        )
        label = geometries[-1]
        self.assertTrue(label.has_vertex_colors())
        colors = np.asarray(label.vertex_colors)
        np.testing.assert_allclose(colors[0], cli_measure._LABEL_COLOR)
        self.assertFalse(np.allclose(colors[0], default_background))

    def test_label_height_independent_of_text_length(self):
        # Fixed after a visibility review: create_text()'s raw output has
        # a FIXED per-character height but a width that grows with the
        # string -- scaling by the mesh's own bounding-box diagonal (the
        # earlier, buggy approach) let a long string's width shrink the
        # effective rendered height to a sliver. Scaling by height
        # directly must keep the rendered height constant regardless of
        # how long the distance/units string is.
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        import cli_measure

        importlib.reload(cli_measure)

        _short_mesh, short_width, short_height, _short_depth = cli_measure._build_local_text_mesh("5", 0.2)
        _long_mesh, long_width, long_height, _long_depth = cli_measure._build_local_text_mesh(
            "2.9076683557878584 (unverified)", 0.2
        )

        self.assertAlmostEqual(short_height, 0.2, places=6)
        self.assertAlmostEqual(long_height, 0.2, places=6)
        # The long string must still be wider than the short one -- the
        # fix constrains height, not the whole label to a fixed box.
        self.assertGreater(long_width, short_width)

    def test_label_card_fully_covers_its_text_footprint(self):
        # The backing card exists to occlude whatever point-cloud
        # geometry would otherwise render behind the label and to
        # guarantee the text's contrast -- it must be at least as large
        # as the text it sits behind, in both local width and height.
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        import cli_measure

        importlib.reload(cli_measure)

        card_mesh, text_mesh = cli_measure._build_local_label_pieces("2.91 (unverified)", 0.2)
        card_bbox = card_mesh.get_axis_aligned_bounding_box()
        text_bbox = text_mesh.get_axis_aligned_bounding_box()
        card_extent = np.asarray(card_bbox.get_max_bound()) - np.asarray(card_bbox.get_min_bound())
        text_extent = np.asarray(text_bbox.get_max_bound()) - np.asarray(text_bbox.get_min_bound())
        self.assertGreater(card_extent[0], text_extent[0])
        self.assertGreater(card_extent[1], text_extent[1])
        # The card must sit behind the text along local Z (the
        # direction that will face the camera/away-from-cloud), not in
        # front of or coplanar with it, so it does not itself hide the
        # text once both are billboarded.
        self.assertLess(card_bbox.get_max_bound()[2], text_bbox.get_min_bound()[2] + 1e-9)
        self.assertEqual(tuple(np.asarray(card_mesh.vertex_colors)[0]), cli_measure._LABEL_CARD_COLOR)

    def test_label_placement_points_away_from_cloud_centroid(self):
        # Fixed after a legibility review: the label must be pushed away
        # from the point cloud's own centroid (not an arbitrary
        # perpendicular direction), so it is less likely to land inside
        # dense point-cloud geometry.
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        import cli_measure

        importlib.reload(cli_measure)

        rng = np.random.default_rng(0)
        # A cloud shifted well away from the origin along +X, so its
        # centroid is unambiguous.
        points = rng.uniform(-0.1, 0.1, size=(200, 3)) + np.array([10.0, 0.0, 0.0])
        cloud = o3d.geometry.PointCloud()
        cloud.points = o3d.utility.Vector3dVector(points)

        point_a = (10.0, -0.05, 0.0)
        point_b = (10.0, 0.05, 0.0)
        label_position, forward_direction, _label_height = cli_measure._compute_label_placement(
            cloud, point_a, point_b
        )
        cloud_centroid = points.mean(axis=0)
        midpoint = np.array([(point_a[i] + point_b[i]) / 2.0 for i in range(3)])
        # The label must be farther from the cloud's centroid than the
        # segment's own midpoint is.
        self.assertGreater(
            np.linalg.norm(label_position - cloud_centroid), np.linalg.norm(midpoint - cloud_centroid)
        )
        # The forward direction must be (at least loosely) pointing away
        # from the centroid, not towards it.
        self.assertGreater(np.dot(forward_direction, midpoint - cloud_centroid), 0.0)

    def test_billboard_rotation_faces_requested_direction(self):
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        import cli_measure

        importlib.reload(cli_measure)

        for forward in (
            np.array([1.0, 0.0, 0.0]),
            np.array([0.0, 1.0, 0.0]),
            np.array([0.0, 0.0, 1.0]),
            np.array([1.0, 1.0, 1.0]) / np.sqrt(3.0),
        ):
            rotation = cli_measure._billboard_rotation_matrix(forward)
            # Local +Z (the mesh's own face-normal axis) must map to the
            # requested forward direction.
            np.testing.assert_allclose(rotation @ np.array([0.0, 0.0, 1.0]), forward, atol=1e-9)
            # The result must be a proper rotation (orthonormal, no
            # reflection), so the text is never mirrored/unreadable.
            np.testing.assert_allclose(rotation.T @ rotation, np.eye(3), atol=1e-9)
            self.assertAlmostEqual(float(np.linalg.det(rotation)), 1.0, places=9)

    def test_real_scan_label_height_matches_intended_fraction(self):
        # Direct reproduction of the real bug: against the actual
        # barracks scan, the pre-fix label height came out to roughly
        # 0.0011 x the cloud's own bounding-box diagonal (about 16x
        # smaller than the intended 0.02 fraction) because scaling used
        # the label's full bounding-box diagonal instead of its fixed
        # per-character height. This checks _compute_label_placement()'s
        # own returned label_height directly (rather than measuring a
        # world-space, billboard-rotated mesh's axis-aligned bounding
        # box, which would no longer equal the local height once the
        # label is rotated to face away from the cloud).
        if not REAL_PROCESSED_CLOUD_PATH.exists():
            self.skipTest("Real processed point cloud not present locally.")
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        import cli_measure
        from measurements.measurement_point import point_from_coordinate

        importlib.reload(cli_measure)

        real_cloud = o3d.io.read_point_cloud(str(REAL_PROCESSED_CLOUD_PATH))
        bbox = real_cloud.get_axis_aligned_bounding_box()
        diagonal = float(
            np.linalg.norm(np.asarray(bbox.get_max_bound()) - np.asarray(bbox.get_min_bound()))
        )
        points = np.asarray(real_cloud.points)
        point_a = point_from_coordinate(tuple(float(v) for v in points[0]), "a")
        point_b = point_from_coordinate(tuple(float(v) for v in points[1000]), "b")

        _label_position, _forward_direction, label_height = cli_measure._compute_label_placement(
            real_cloud, point_a.coordinate, point_b.coordinate
        )
        expected_height = diagonal * cli_measure._LABEL_HEIGHT_FRACTION_OF_DIAGONAL
        self.assertAlmostEqual(label_height, expected_height, places=6)
        # Sanity bound: the label must not be a barely-visible sliver
        # relative to the whole scene (the original bug's symptom).
        self.assertGreater(label_height / diagonal, 0.005)


@unittest.skipUnless(
    REAL_PROCESSED_CLOUD_PATH.exists() and REAL_PLANE_REPORT_PATH.exists() and REAL_PLANE_00_PATH.exists(),
    "Real Virgin 2/3 output not present locally; skipping real-data integration test.",
)
class TestRealScanMeasurement(unittest.TestCase):
    """Opt-in: run the full CLI against the real processed cloud and the
    real Virgin 3 plane report/plane cloud. Skips cleanly if not present."""

    def test_real_index_based_measurement(self):
        result = run_cli(
            [
                "scans/processed/barracks_cloud.ply",
                "--point-a-index", "0",
                "--point-b-index", "1000",
            ]
        )
        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("Distance:", result.stdout)

    def test_real_snap_to_detected_plane(self):
        with tempfile.TemporaryDirectory() as tmp:
            report_path = Path(tmp) / "measurement.json"
            result = run_cli(
                [
                    "scans/processed/barracks_cloud.ply",
                    "--point-a-index", "0",
                    "--point-b-coordinate", "0,0,0",
                    "--snap-b-plane-report", "scans/processed/barracks_planes.json",
                    "--snap-b-plane-cloud", "scans/processed/barracks_planes/plane_00.ply",
                    "--snap-b-plane-index", "0",
                    "--snap-b-mode", "nearest",
                    "--report", report_path,
                ]
            )
            self.assertEqual(result.returncode, EXIT_OK, result.stderr)
            self.assertTrue(report_path.exists())
            with open(report_path, encoding="utf-8") as f:
                data = json.load(f)
            self.assertEqual(data["endpoints"]["point_b"]["provenance"], "observed_point")
            self.assertEqual(data["endpoints"]["point_b"]["details"]["plane_index"], 0)


if __name__ == "__main__":
    unittest.main()
