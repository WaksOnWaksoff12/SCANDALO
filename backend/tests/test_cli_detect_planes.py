"""Tests for cli_detect_planes.py.

Most tests invoke the CLI as a real subprocess (matching actual usage)
to verify exit codes, stdout/stderr messages, and output files, using a
small noiseless synthetic "room corner" point cloud (one floor, two
walls) written to a .ply file. One test imports the module directly and
monkeypatches Open3D's visualization call so --visualize can be
exercised without opening a real GUI window during automated testing
(same pattern as test_cli_inspect.py); the actual visual check is
manual. A separate opt-in suite at the bottom runs against the real
processed point cloud from Virgin 2 (scans/processed/barracks_cloud.ply).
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
CLI_PATH = PROJECT_ROOT / "backend" / "cli_detect_planes.py"
PYTHON = PROJECT_ROOT / ".venv312" / "Scripts" / "python.exe"
REAL_PROCESSED_CLOUD_PATH = PROJECT_ROOT / "scans" / "processed" / "barracks_cloud.ply"

EXIT_OK = 0
EXIT_LOAD_ERROR = 1
EXIT_DETECTION_ERROR = 2
EXIT_REPORT_ERROR = 3
EXIT_OUTPUT_WRITE_ERROR = 4


def run_cli(args):
    cmd = [str(PYTHON), str(CLI_PATH)] + [str(a) for a in args]
    return subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=120)


def _write_synthetic_box_obj(path: Path):
    mesh = o3d.geometry.TriangleMesh.create_box(width=1.0, height=1.0, depth=1.0)
    mesh.compute_vertex_normals()
    o3d.io.write_triangle_mesh(str(path), mesh)


def _write_room_corner_ply(path: Path, extent: float = 5.0, points_per_plane: int = 500):
    """Noiseless floor (z=0) + two walls (x=0, y=0), each spanning
    [0, extent] x [0, extent] in their free coordinates -- deterministic
    enough for RANSAC to reliably recover all three exactly."""
    rng = np.random.default_rng(21)

    def _plane(fixed_axis, free_axes):
        free_coords = rng.uniform(0.0, extent, size=(points_per_plane, 2))
        pts = np.zeros((points_per_plane, 3))
        pts[:, free_axes[0]] = free_coords[:, 0]
        pts[:, free_axes[1]] = free_coords[:, 1]
        pts[:, fixed_axis] = 0.0
        return pts

    floor = _plane(2, [0, 1])
    wall_x = _plane(0, [1, 2])
    wall_y = _plane(1, [0, 2])

    all_points = np.vstack([floor, wall_x, wall_y])
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(all_points)
    o3d.io.write_point_cloud(str(path), cloud)


def _write_room_corner_with_noise_ply(path: Path, extent: float = 5.0, points_per_plane: int = 500, num_noise: int = 30):
    rng = np.random.default_rng(22)

    def _plane(fixed_axis, free_axes):
        free_coords = rng.uniform(0.0, extent, size=(points_per_plane, 2))
        pts = np.zeros((points_per_plane, 3))
        pts[:, free_axes[0]] = free_coords[:, 0]
        pts[:, free_axes[1]] = free_coords[:, 1]
        pts[:, fixed_axis] = 0.0
        return pts

    floor = _plane(2, [0, 1])
    wall_x = _plane(0, [1, 2])
    wall_y = _plane(1, [0, 2])
    noise = rng.uniform(extent * 2, extent * 2.5, size=(num_noise, 3))

    all_points = np.vstack([floor, wall_x, wall_y, noise])
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(all_points)
    o3d.io.write_point_cloud(str(path), cloud)


class TestMeshInputRefused(unittest.TestCase):
    def test_mesh_input_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj_path = Path(tmp) / "box.obj"
            _write_synthetic_box_obj(obj_path)
            result = run_cli(
                [obj_path, "--distance-threshold", "0.02", "--num-iterations", "500", "--max-planes", "1"]
            )
            self.assertEqual(result.returncode, EXIT_LOAD_ERROR)
            self.assertIn("point-cloud inputs only", result.stderr)


class TestMissingStoppingRule(unittest.TestCase):
    def test_no_stopping_rule_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            ply_path = Path(tmp) / "cloud.ply"
            _write_room_corner_ply(ply_path)
            result = run_cli([ply_path, "--distance-threshold", "0.02", "--num-iterations", "500"])
            self.assertEqual(result.returncode, EXIT_DETECTION_ERROR)
            self.assertIn("stopping rule", result.stderr)


class TestBasicDetection(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.ply_path = self.tmp_path / "cloud.ply"
        _write_room_corner_ply(self.ply_path)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_detects_three_planes(self):
        result = run_cli(
            [
                self.ply_path,
                "--distance-threshold", "0.01",
                "--num-iterations", "500",
                "--max-planes", "3",
                "--min-inlier-count", "100",
            ]
        )
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("Planes detected: 3", result.stdout)

    def test_no_up_axis_reports_unclassified(self):
        result = run_cli(
            [
                self.ply_path,
                "--distance-threshold", "0.01",
                "--num-iterations", "500",
                "--max-planes", "3",
                "--min-inlier-count", "100",
            ]
        )
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("Up axis: None", result.stdout)
        self.assertIn("unclassified (no orientation reference supplied)", result.stdout)


class TestUpAxisClassification(unittest.TestCase):
    def test_up_axis_classifies_floor_and_walls(self):
        with tempfile.TemporaryDirectory() as tmp:
            ply_path = Path(tmp) / "cloud.ply"
            _write_room_corner_ply(ply_path)
            result = run_cli(
                [
                    ply_path,
                    "--distance-threshold", "0.01",
                    "--num-iterations", "500",
                    "--max-planes", "3",
                    "--min-inlier-count", "100",
                    "--up-axis", "+z",
                ]
            )
            self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
            self.assertIn("floor_candidate", result.stdout)
            self.assertIn("wall_candidate", result.stdout)

    def test_invalid_up_axis_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            ply_path = Path(tmp) / "cloud.ply"
            _write_room_corner_ply(ply_path)
            result = run_cli(
                [
                    ply_path,
                    "--distance-threshold", "0.01",
                    "--num-iterations", "500",
                    "--max-planes", "1",
                    "--up-axis", "banana",
                ]
            )
            self.assertEqual(result.returncode, EXIT_DETECTION_ERROR)
            self.assertIn("Unknown up_axis", result.stderr)


class TestReportWriting(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.ply_path = self.tmp_path / "cloud.ply"
        _write_room_corner_ply(self.ply_path)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def _base_args(self):
        return [
            self.ply_path,
            "--distance-threshold", "0.01",
            "--num-iterations", "500",
            "--max-planes", "3",
            "--min-inlier-count", "100",
        ]

    def test_report_written_with_expected_shape(self):
        report_path = self.tmp_path / "report.json"
        result = run_cli(self._base_args() + ["--report", report_path])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        with open(report_path) as f:
            data = json.load(f)
        self.assertEqual(data["summary"]["plane_count"], 3)
        self.assertEqual(set(data.keys()), {"metadata", "parameters", "planes", "summary", "notes"})

    def test_report_refuses_overwrite_without_flag(self):
        report_path = self.tmp_path / "report.json"
        first = run_cli(self._base_args() + ["--report", report_path])
        self.assertEqual(first.returncode, EXIT_OK, msg=first.stderr)
        second = run_cli(self._base_args() + ["--report", report_path])
        self.assertEqual(second.returncode, EXIT_REPORT_ERROR)

    def test_report_overwrite_flag_allows_replace(self):
        report_path = self.tmp_path / "report.json"
        run_cli(self._base_args() + ["--report", report_path])
        second = run_cli(self._base_args() + ["--report", report_path, "--overwrite-report"])
        self.assertEqual(second.returncode, EXIT_OK, msg=second.stderr)

    def test_report_into_scans_original_dir_refused(self):
        fake_scans_original = self.tmp_path / "scans" / "original"
        fake_scans_original.mkdir(parents=True)
        report_path = fake_scans_original / "sneaky.json"
        result = run_cli(self._base_args() + ["--report", report_path])
        self.assertEqual(result.returncode, EXIT_REPORT_ERROR)
        self.assertFalse(report_path.exists())


class TestSavePlanesAndUnassigned(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_save_planes_dir_writes_one_file_per_plane(self):
        ply_path = self.tmp_path / "cloud.ply"
        _write_room_corner_ply(ply_path)
        planes_dir = self.tmp_path / "planes"
        result = run_cli(
            [
                ply_path,
                "--distance-threshold", "0.01",
                "--num-iterations", "500",
                "--max-planes", "3",
                "--min-inlier-count", "100",
                "--save-planes-dir", planes_dir,
            ]
        )
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertTrue((planes_dir / "plane_00.ply").exists())
        self.assertTrue((planes_dir / "plane_01.ply").exists())
        self.assertTrue((planes_dir / "plane_02.ply").exists())

    def test_save_unassigned_writes_remainder_when_present(self):
        ply_path = self.tmp_path / "cloud.ply"
        _write_room_corner_with_noise_ply(ply_path, num_noise=30)
        unassigned_path = self.tmp_path / "unassigned.ply"
        result = run_cli(
            [
                ply_path,
                "--distance-threshold", "0.01",
                "--num-iterations", "500",
                "--min-inlier-count", "100",
                "--save-unassigned", unassigned_path,
            ]
        )
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertTrue(unassigned_path.exists())

    def test_save_unassigned_notes_when_nothing_unassigned(self):
        ply_path = self.tmp_path / "cloud.ply"
        _write_room_corner_ply(ply_path)
        unassigned_path = self.tmp_path / "unassigned.ply"
        result = run_cli(
            [
                ply_path,
                "--distance-threshold", "0.01",
                "--num-iterations", "500",
                "--max-planes", "10",
                "--min-inlier-count", "1",
                "--save-unassigned", unassigned_path,
            ]
        )
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertFalse(unassigned_path.exists())
        self.assertIn("nothing to save", result.stderr)

    def test_save_planes_dir_refuses_overwrite_without_flag(self):
        ply_path = self.tmp_path / "cloud.ply"
        _write_room_corner_ply(ply_path)
        planes_dir = self.tmp_path / "planes"
        args = [
            ply_path,
            "--distance-threshold", "0.01",
            "--num-iterations", "500",
            "--max-planes", "3",
            "--min-inlier-count", "100",
            "--save-planes-dir", planes_dir,
        ]
        first = run_cli(args)
        self.assertEqual(first.returncode, EXIT_OK, msg=first.stderr)
        second = run_cli(args)
        self.assertEqual(second.returncode, EXIT_OUTPUT_WRITE_ERROR)

    def test_save_planes_dir_overwrite_flag_allows_replace(self):
        ply_path = self.tmp_path / "cloud.ply"
        _write_room_corner_ply(ply_path)
        planes_dir = self.tmp_path / "planes"
        args = [
            ply_path,
            "--distance-threshold", "0.01",
            "--num-iterations", "500",
            "--max-planes", "3",
            "--min-inlier-count", "100",
            "--save-planes-dir", planes_dir,
        ]
        run_cli(args)
        second = run_cli(args + ["--overwrite-output"])
        self.assertEqual(second.returncode, EXIT_OK, msg=second.stderr)

    def test_save_planes_dir_into_scans_original_refused(self):
        ply_path = self.tmp_path / "cloud.ply"
        _write_room_corner_ply(ply_path)
        fake_scans_original = self.tmp_path / "scans" / "original"
        fake_scans_original.mkdir(parents=True)
        result = run_cli(
            [
                ply_path,
                "--distance-threshold", "0.01",
                "--num-iterations", "500",
                "--max-planes", "3",
                "--min-inlier-count", "100",
                "--save-planes-dir", fake_scans_original,
            ]
        )
        self.assertEqual(result.returncode, EXIT_OUTPUT_WRITE_ERROR)


class TestInvalidPaths(unittest.TestCase):
    def test_missing_file_errors(self):
        result = run_cli(
            ["does_not_exist.ply", "--distance-threshold", "0.02", "--num-iterations", "500", "--max-planes", "1"]
        )
        self.assertEqual(result.returncode, EXIT_LOAD_ERROR)
        self.assertIn("Error", result.stderr)

    def test_missing_required_argument_exits_nonzero(self):
        result = run_cli(["does_not_exist.ply"])
        self.assertNotEqual(result.returncode, EXIT_OK)


class TestCliVisualizeFlagRouting(unittest.TestCase):
    """--visualize must reach Open3D's viewer call. The call itself is
    monkeypatched so no GUI window actually opens during automated tests."""

    def test_visualize_flag_triggers_draw_geometries_call(self):
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        import cli_detect_planes

        importlib.reload(cli_detect_planes)

        calls = []
        original = cli_detect_planes.o3d.visualization.draw_geometries
        cli_detect_planes.o3d.visualization.draw_geometries = lambda *a, **k: calls.append((a, k))
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ply_path = Path(tmp) / "cloud.ply"
                _write_room_corner_ply(ply_path)

                exit_code = cli_detect_planes.run(
                    [
                        str(ply_path),
                        "--distance-threshold", "0.01",
                        "--num-iterations", "500",
                        "--max-planes", "3",
                        "--min-inlier-count", "100",
                        "--visualize",
                    ]
                )
        finally:
            cli_detect_planes.o3d.visualization.draw_geometries = original

        self.assertEqual(exit_code, cli_detect_planes.EXIT_OK)
        self.assertEqual(len(calls), 1)


class TestRealScanExport(unittest.TestCase):
    """Opt-in: run the full CLI against the real processed point cloud
    produced by Virgin 2. Skips cleanly if that file isn't present."""

    @unittest.skipUnless(
        REAL_PROCESSED_CLOUD_PATH.exists(),
        f"Real processed point cloud not found at {REAL_PROCESSED_CLOUD_PATH}",
    )
    def test_real_processed_cloud_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            report_path = Path(tmp) / "barracks_planes.json"
            result = run_cli(
                [
                    REAL_PROCESSED_CLOUD_PATH,
                    "--distance-threshold", "0.02",
                    "--num-iterations", "300",
                    "--max-planes", "3",
                    "--min-inlier-count", "500",
                    "--report", report_path,
                ]
            )
            self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
            self.assertTrue(report_path.exists())
            with open(report_path) as f:
                data = json.load(f)
            self.assertGreaterEqual(data["summary"]["plane_count"], 1)


if __name__ == "__main__":
    unittest.main()
