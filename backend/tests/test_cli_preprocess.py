"""Tests for cli_preprocess.py.

Invokes the CLI as a real subprocess (matching actual usage) to verify
exit codes, stdout/stderr messages, and output files. Uses small
synthetic meshes/point counts throughout so this stays fast and avoids
writing unnecessarily large files during automated testing. A separate
opt-in suite at the bottom runs the full pipeline against the real JOHN
RICK BARRACKS export (modest point counts, output written only to a
temp directory -- never into scans/processed/ as a side effect of
testing).
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CLI_PATH = PROJECT_ROOT / "backend" / "cli_preprocess.py"
PYTHON = PROJECT_ROOT / ".venv312" / "Scripts" / "python.exe"
REAL_SCAN_PATH = PROJECT_ROOT / "scans" / "original" / "JOHN RICK BARRACKS.obj"

# Exit codes, kept in sync with cli_preprocess.py's own constants.
EXIT_OK = 0
EXIT_LOAD_ERROR = 1
EXIT_REPORT_ERROR = 2
EXIT_PREPROCESSING_ERROR = 3
EXIT_OUTPUT_WRITE_ERROR = 4


def run_cli(args):
    cmd = [str(PYTHON), str(CLI_PATH)] + [str(a) for a in args]
    return subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=120)


def _write_synthetic_box_obj(path: Path, width=1.0, height=2.0, depth=3.0):
    mesh = o3d.geometry.TriangleMesh.create_box(width=width, height=height, depth=depth)
    mesh.compute_vertex_normals()
    o3d.io.write_triangle_mesh(str(path), mesh)


def _write_synthetic_cloud_with_outliers(path: Path, num_inliers=400, num_outliers=10):
    rng = np.random.default_rng(11)
    inliers = rng.random((num_inliers, 3))
    outliers = np.full((num_outliers, 3), 50.0) + rng.random((num_outliers, 3))
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(np.vstack([inliers, outliers]))
    o3d.io.write_point_cloud(str(path), cloud)


class TestMeshInputRequiresSamplePoints(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.obj_path = self.tmp_path / "box.obj"
        _write_synthetic_box_obj(self.obj_path)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_mesh_without_sample_points_errors(self):
        result = run_cli([self.obj_path])
        self.assertEqual(result.returncode, EXIT_PREPROCESSING_ERROR)
        self.assertIn("--sample-points is required", result.stderr)

    def test_mesh_with_sample_points_succeeds(self):
        result = run_cli([self.obj_path, "--sample-points", "300"])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("sample_mesh_to_point_cloud", result.stdout)
        self.assertIn("point count: 8 -> 300", result.stdout)

    def test_poisson_disk_method_accepted(self):
        result = run_cli(
            [self.obj_path, "--sample-points", "200", "--sample-method", "poisson_disk"]
        )
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("poisson_disk", result.stdout)


class TestPointCloudInputIgnoresSampling(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.pcd_path = self.tmp_path / "cloud.pcd"
        _write_synthetic_cloud_with_outliers(self.pcd_path, num_outliers=0)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_point_cloud_input_runs_without_sample_points(self):
        result = run_cli([self.pcd_path])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)

    def test_sample_points_on_point_cloud_input_is_noted_and_ignored(self):
        result = run_cli([self.pcd_path, "--sample-points", "100"])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("does not need sampling", result.stderr)


class TestDownsamplingStage(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.pcd_path = self.tmp_path / "cloud.pcd"
        _write_synthetic_cloud_with_outliers(self.pcd_path, num_inliers=2000, num_outliers=0)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_voxel_size_runs_downsample_stage(self):
        result = run_cli([self.pcd_path, "--voxel-size", "0.2"])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("downsample_point_cloud", result.stdout)

    def test_omitting_voxel_size_skips_downsample_stage(self):
        result = run_cli([self.pcd_path])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertNotIn("downsample_point_cloud", result.stdout)


class TestOutlierRemovalStage(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.pcd_path = self.tmp_path / "cloud.pcd"
        _write_synthetic_cloud_with_outliers(self.pcd_path, num_inliers=500, num_outliers=15)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_nb_neighbors_without_std_ratio_errors(self):
        result = run_cli([self.pcd_path, "--nb-neighbors", "20"])
        self.assertEqual(result.returncode, EXIT_PREPROCESSING_ERROR)
        self.assertIn("must be given together", result.stderr)

    def test_std_ratio_without_nb_neighbors_errors(self):
        result = run_cli([self.pcd_path, "--std-ratio", "2.0"])
        self.assertEqual(result.returncode, EXIT_PREPROCESSING_ERROR)

    def test_both_given_runs_outlier_removal(self):
        result = run_cli([self.pcd_path, "--nb-neighbors", "20", "--std-ratio", "2.0"])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("remove_statistical_outliers", result.stdout)


class TestOutputWriting(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.obj_path = self.tmp_path / "box.obj"
        _write_synthetic_box_obj(self.obj_path)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_output_writes_ply_with_correct_point_count(self):
        output_path = self.tmp_path / "out" / "cloud.ply"
        result = run_cli([self.obj_path, "--sample-points", "250", "--output", output_path])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertTrue(output_path.exists())
        reloaded = o3d.io.read_point_cloud(str(output_path))
        self.assertEqual(len(reloaded.points), 250)

    def test_output_refuses_overwrite_without_flag(self):
        output_path = self.tmp_path / "cloud.ply"
        first = run_cli([self.obj_path, "--sample-points", "100", "--output", output_path])
        self.assertEqual(first.returncode, EXIT_OK, msg=first.stderr)

        second = run_cli([self.obj_path, "--sample-points", "100", "--output", output_path])
        self.assertEqual(second.returncode, EXIT_OUTPUT_WRITE_ERROR)

    def test_output_overwrite_flag_allows_replace(self):
        output_path = self.tmp_path / "cloud.ply"
        run_cli([self.obj_path, "--sample-points", "100", "--output", output_path])
        second = run_cli(
            [self.obj_path, "--sample-points", "150", "--output", output_path, "--overwrite-output"]
        )
        self.assertEqual(second.returncode, EXIT_OK, msg=second.stderr)

    def test_output_into_scans_original_dir_refused(self):
        fake_scans_original = self.tmp_path / "scans" / "original"
        fake_scans_original.mkdir(parents=True)
        output_path = fake_scans_original / "sneaky.ply"
        result = run_cli([self.obj_path, "--sample-points", "100", "--output", output_path])
        self.assertEqual(result.returncode, EXIT_OUTPUT_WRITE_ERROR)
        self.assertFalse(output_path.exists())

    def test_original_scan_untouched_after_processing(self):
        original_bytes = self.obj_path.read_bytes()
        output_path = self.tmp_path / "cloud.ply"
        run_cli([self.obj_path, "--sample-points", "100", "--output", output_path])
        self.assertEqual(self.obj_path.read_bytes(), original_bytes)


class TestSaveRemovedOutliers(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.pcd_path = self.tmp_path / "cloud.pcd"
        _write_synthetic_cloud_with_outliers(self.pcd_path, num_inliers=500, num_outliers=15)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_saves_removed_points_when_outlier_removal_ran(self):
        removed_path = self.tmp_path / "removed.ply"
        result = run_cli(
            [
                self.pcd_path,
                "--nb-neighbors", "20",
                "--std-ratio", "2.0",
                "--save-removed-outliers", removed_path,
            ]
        )
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertTrue(removed_path.exists())

    def test_noop_note_when_outlier_removal_did_not_run(self):
        removed_path = self.tmp_path / "removed.ply"
        result = run_cli([self.pcd_path, "--save-removed-outliers", removed_path])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertFalse(removed_path.exists())
        self.assertIn("did not run", result.stderr)


class TestReportWriting(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.obj_path = self.tmp_path / "box.obj"
        _write_synthetic_box_obj(self.obj_path)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_report_written_with_expected_shape(self):
        report_path = self.tmp_path / "report.json"
        result = run_cli(
            [self.obj_path, "--sample-points", "200", "--voxel-size", "0.3", "--report", report_path]
        )
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        with open(report_path) as f:
            data = json.load(f)
        self.assertEqual(data["summary"]["stage_count"], 2)
        self.assertEqual(data["stages"][0]["operation"], "sample_mesh_to_point_cloud (uniform)")
        self.assertEqual(data["stages"][1]["operation"], "downsample_point_cloud")

    def test_report_refuses_overwrite_without_flag(self):
        report_path = self.tmp_path / "report.json"
        first = run_cli([self.obj_path, "--sample-points", "100", "--report", report_path])
        self.assertEqual(first.returncode, EXIT_OK, msg=first.stderr)
        second = run_cli([self.obj_path, "--sample-points", "100", "--report", report_path])
        self.assertEqual(second.returncode, EXIT_REPORT_ERROR)

    def test_report_overwrite_flag_allows_replace(self):
        report_path = self.tmp_path / "report.json"
        run_cli([self.obj_path, "--sample-points", "100", "--report", report_path])
        second = run_cli(
            [self.obj_path, "--sample-points", "150", "--report", report_path, "--overwrite-report"]
        )
        self.assertEqual(second.returncode, EXIT_OK, msg=second.stderr)

    def test_report_into_scans_original_dir_refused(self):
        fake_scans_original = self.tmp_path / "scans" / "original"
        fake_scans_original.mkdir(parents=True)
        report_path = fake_scans_original / "sneaky.json"
        result = run_cli([self.obj_path, "--sample-points", "100", "--report", report_path])
        self.assertEqual(result.returncode, EXIT_REPORT_ERROR)
        self.assertFalse(report_path.exists())


class TestInvalidPaths(unittest.TestCase):
    def test_missing_file_errors(self):
        result = run_cli(["does_not_exist.obj"])
        self.assertEqual(result.returncode, EXIT_LOAD_ERROR)
        self.assertIn("Error", result.stderr)

    def test_missing_argument_exits_nonzero(self):
        result = run_cli([])
        self.assertNotEqual(result.returncode, EXIT_OK)


class TestFullPipeline(unittest.TestCase):
    def test_sample_downsample_outlier_removal_output_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            obj_path = tmp_path / "box.obj"
            _write_synthetic_box_obj(obj_path, width=2.0, height=2.0, depth=2.0)
            output_path = tmp_path / "cloud.ply"
            report_path = tmp_path / "report.json"

            result = run_cli(
                [
                    obj_path,
                    "--sample-points", "3000",
                    "--voxel-size", "0.1",
                    "--nb-neighbors", "16",
                    "--std-ratio", "2.0",
                    "--output", output_path,
                    "--report", report_path,
                ]
            )
            self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
            self.assertTrue(output_path.exists())
            with open(report_path) as f:
                data = json.load(f)
            self.assertEqual(data["summary"]["stage_count"], 3)


class TestRealScanExport(unittest.TestCase):
    """Opt-in: run the full CLI pipeline against the real JOHN RICK
    BARRACKS export. Skips cleanly if the file isn't present. Keeps the
    sample count modest and writes outputs only to a temp directory, not
    into the project's own scans/processed/."""

    @unittest.skipUnless(
        REAL_SCAN_PATH.exists(), f"Real scan export not found at {REAL_SCAN_PATH}"
    )
    def test_real_scan_full_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            output_path = tmp_path / "barracks_cloud.ply"
            report_path = tmp_path / "barracks_report.json"

            result = run_cli(
                [
                    REAL_SCAN_PATH,
                    "--sample-points", "20000",
                    "--voxel-size", "0.05",
                    "--nb-neighbors", "16",
                    "--std-ratio", "2.0",
                    "--output", output_path,
                    "--report", report_path,
                ]
            )
            self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
            self.assertTrue(output_path.exists())
            self.assertTrue(report_path.exists())
            with open(report_path) as f:
                data = json.load(f)
            self.assertEqual(data["summary"]["stage_count"], 3)
            # The real export has no vertex colors, only a UV texture --
            # the sampling stage must say so, not silently drop it.
            self.assertFalse(data["stages"][0]["attribute_notes"]["colors_carried_over"])


if __name__ == "__main__":
    unittest.main()
