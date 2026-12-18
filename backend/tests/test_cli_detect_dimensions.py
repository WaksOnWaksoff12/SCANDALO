"""Tests for cli_detect_dimensions.py.

Most tests invoke the CLI as a real subprocess (same convention as
test_cli_detect_planes.py / test_cli_measure.py) against small synthetic
point clouds and hand-built plane-report/plane-cloud fixture files. One
test imports the module directly and monkeypatches Open3D's
visualization call so --visualize can be exercised without opening a
real GUI window. A separate opt-in suite at the bottom runs against the
real Virgin 2/3 output (scans/processed/barracks_cloud.ply +
barracks_planes.json + barracks_planes/plane_00..05.ply) using the
approved initial real-scan experimental parameters.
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
CLI_PATH = PROJECT_ROOT / "backend" / "cli_detect_dimensions.py"
PYTHON = PROJECT_ROOT / ".venv312" / "Scripts" / "python.exe"

REAL_PROCESSED_CLOUD_PATH = PROJECT_ROOT / "scans" / "processed" / "barracks_cloud.ply"
REAL_PLANES_REPORT_PATH = PROJECT_ROOT / "scans" / "processed" / "barracks_planes.json"
REAL_PLANES_DIR = PROJECT_ROOT / "scans" / "processed" / "barracks_planes"

EXIT_OK = 0
EXIT_LOAD_ERROR = 1
EXIT_CORRESPONDENCE_ERROR = 2
EXIT_DETECTION_ERROR = 3
EXIT_REPORT_ERROR = 4


def run_cli(args):
    cmd = [str(PYTHON), str(CLI_PATH)] + [str(a) for a in args]
    return subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=120)


def _grid_points(center, u_range=2.0, v_range=2.0, num=5, z=0.0):
    us = np.linspace(-u_range, u_range, num)
    vs = np.linspace(-v_range, v_range, num)
    points = []
    for uu in us:
        for vv in vs:
            points.append([center[0] + uu, center[1] + vv, z])
    return np.array(points)


def _write_ply(path: Path, points: np.ndarray):
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(np.asarray(points, dtype=float))
    o3d.io.write_point_cloud(str(path), cloud)


def _centroid_and_extent(points) -> tuple:
    points = np.asarray(points, dtype=float)
    centroid = tuple(float(v) for v in points.mean(axis=0))
    extent = tuple(float(v) for v in (points.max(axis=0) - points.min(axis=0)))
    return centroid, extent


def _plane_entry(plane_index, points, normal, inlier_fraction=0.4, rms_residual=0.001, max_abs_residual=0.003):
    centroid, extent = _centroid_and_extent(points)
    bbox_min = points.min(axis=0)
    bbox_max = points.max(axis=0)
    return {
        "plane_index": plane_index,
        "normal": list(normal),
        "centroid": list(centroid),
        "extent": list(extent),
        "bounding_box_min": [float(v) for v in bbox_min],
        "bounding_box_max": [float(v) for v in bbox_max],
        "inlier_count": len(points),
        "inlier_fraction_of_original": inlier_fraction,
        "rms_residual": rms_residual,
        "max_abs_residual": max_abs_residual,
        "classification": "unclassified (no orientation reference supplied)",
        "classification_evidence": {},
        "warnings": [],
    }


def _write_two_plane_fixture(tmp_path: Path, separation: float = 1.0):
    """Builds a scan cloud, a two-plane Virgin 3-style report, and the
    two real plane clouds it describes -- a clean, parallel,
    fully-overlapping, well-separated, well-supported pair that should
    be accepted under the approved default experimental parameters."""
    scan_path = tmp_path / "scene.ply"
    points_a = _grid_points((0, 0), z=0.0)
    points_b = _grid_points((0, 0), z=separation)
    _write_ply(scan_path, np.vstack([points_a, points_b]))

    planes_dir = tmp_path / "planes"
    planes_dir.mkdir()
    _write_ply(planes_dir / "plane_00.ply", points_a)
    _write_ply(planes_dir / "plane_01.ply", points_b)

    report_path = tmp_path / "planes.json"
    report = {
        "metadata": {"source_path": str(scan_path), "coordinate_units": "unverified"},
        "parameters": {"distance_threshold": 0.02},
        "planes": [
            _plane_entry(0, points_a, (0.0, 0.0, 1.0)),
            _plane_entry(1, points_b, (0.0, 0.0, 1.0)),
        ],
        "summary": {"plane_count": 2},
        "notes": [],
    }
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f)

    return scan_path, report_path, planes_dir


def _write_synthetic_box_obj(path: Path):
    mesh = o3d.geometry.TriangleMesh.create_box(width=1.0, height=1.0, depth=1.0)
    mesh.compute_vertex_normals()
    o3d.io.write_triangle_mesh(str(path), mesh)


class TestMeshInputRefused(unittest.TestCase):
    def test_mesh_input_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            obj_path = tmp_path / "box.obj"
            _write_synthetic_box_obj(obj_path)
            _, report_path, planes_dir = _write_two_plane_fixture(tmp_path)
            result = run_cli(
                [obj_path, "--planes-report", report_path, "--planes-dir", planes_dir]
            )
            self.assertEqual(result.returncode, EXIT_LOAD_ERROR)
            self.assertIn("point-cloud inputs only", result.stderr)


class TestBasicAcceptedRun(unittest.TestCase):
    def test_accepted_candidate_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            scan_path, report_path, planes_dir = _write_two_plane_fixture(Path(tmp))
            result = run_cli(
                [
                    scan_path,
                    "--planes-report", report_path,
                    "--planes-dir", planes_dir,
                    "--angle-tolerance-deg", "5",
                    "--min-overlap-fraction", "0.20",
                    "--min-support-fraction", "0.03",
                    "--min-separation-multiplier", "5",
                ]
            )
            self.assertEqual(result.returncode, EXIT_OK, result.stderr)
            self.assertIn("Accepted dimension candidates: 1", result.stdout)
            self.assertIn("fitted_plane_separation", result.stdout)

    def test_rejected_pair_reasons_are_printed(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            # Separation far too small (0.001) relative to the recorded
            # distance_threshold (0.02) x min_separation_multiplier (5) --
            # should be rejected as degenerate.
            scan_path, report_path, planes_dir = _write_two_plane_fixture(tmp_path, separation=0.001)
            result = run_cli([scan_path, "--planes-report", report_path, "--planes-dir", planes_dir])
            self.assertEqual(result.returncode, EXIT_OK, result.stderr)
            self.assertIn("Accepted dimension candidates: 0", result.stdout)
            self.assertIn("Rejected plane pairs: 1", result.stdout)
            self.assertIn("degenerate", result.stdout)


class TestMissingPlaneCloud(unittest.TestCase):
    def test_missing_plane_cloud_file_is_a_load_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            scan_path, report_path, planes_dir = _write_two_plane_fixture(tmp_path)
            (planes_dir / "plane_01.ply").unlink()
            result = run_cli([scan_path, "--planes-report", report_path, "--planes-dir", planes_dir])
            self.assertEqual(result.returncode, EXIT_LOAD_ERROR)
            self.assertIn("no saved cloud", result.stderr)


class TestCorrespondenceRejection(unittest.TestCase):
    def test_source_path_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            scan_path, report_path, planes_dir = _write_two_plane_fixture(tmp_path)

            with open(report_path, encoding="utf-8") as f:
                report = json.load(f)
            report["metadata"]["source_path"] = "a/completely/different/scan.ply"
            with open(report_path, "w", encoding="utf-8") as f:
                json.dump(report, f)

            result = run_cli([scan_path, "--planes-report", report_path, "--planes-dir", planes_dir])
            self.assertEqual(result.returncode, EXIT_CORRESPONDENCE_ERROR)
            self.assertIn("correspondence", result.stderr.lower())


class TestReportWriting(unittest.TestCase):
    def test_writes_report_with_artifact_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            scan_path, report_path, planes_dir = _write_two_plane_fixture(tmp_path)
            out_report = tmp_path / "out" / "candidates.json"

            result = run_cli(
                [scan_path, "--planes-report", report_path, "--planes-dir", planes_dir, "--report", out_report]
            )
            self.assertEqual(result.returncode, EXIT_OK, result.stderr)
            self.assertTrue(out_report.exists())
            with open(out_report, encoding="utf-8") as f:
                data = json.load(f)
            self.assertEqual(data["summary"]["candidate_count"], 1)
            self.assertIn("plane_report_sha256", data["metadata"]["artifact_hashes"])
            self.assertIn("0", data["metadata"]["artifact_hashes"]["plane_cloud_sha256"])

    def test_refuses_to_overwrite_without_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            scan_path, report_path, planes_dir = _write_two_plane_fixture(tmp_path)
            out_report = tmp_path / "candidates.json"

            first = run_cli(
                [scan_path, "--planes-report", report_path, "--planes-dir", planes_dir, "--report", out_report]
            )
            self.assertEqual(first.returncode, EXIT_OK, first.stderr)

            second = run_cli(
                [scan_path, "--planes-report", report_path, "--planes-dir", planes_dir, "--report", out_report]
            )
            self.assertEqual(second.returncode, EXIT_REPORT_ERROR)

            third = run_cli(
                [
                    scan_path, "--planes-report", report_path, "--planes-dir", planes_dir,
                    "--report", out_report, "--overwrite-report",
                ]
            )
            self.assertEqual(third.returncode, EXIT_OK, third.stderr)

    def test_refuses_report_inside_original_scans_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            scan_path, report_path, planes_dir = _write_two_plane_fixture(tmp_path)
            bad_destination = tmp_path / "scans" / "original" / "candidates.json"
            result = run_cli(
                [
                    scan_path, "--planes-report", report_path, "--planes-dir", planes_dir,
                    "--report", bad_destination,
                ]
            )
            self.assertEqual(result.returncode, EXIT_REPORT_ERROR)


class TestCliVisualizeFlagRouting(unittest.TestCase):
    """Imports the module directly and monkeypatches Open3D's
    visualization entry point, so --visualize's code path is exercised
    without opening a real GUI window (same pattern as
    test_cli_detect_planes.py / test_cli_measure.py); the actual visual
    check is manual."""

    def test_visualize_flag_invokes_draw_geometries(self):
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        cli_module = importlib.import_module("cli_detect_dimensions")
        importlib.reload(cli_module)

        calls = []
        original = cli_module.o3d.visualization.draw_geometries
        cli_module.o3d.visualization.draw_geometries = lambda *a, **k: calls.append((a, k))
        try:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                scan_path, report_path, planes_dir = _write_two_plane_fixture(tmp_path)
                exit_code = cli_module.run(
                    [
                        str(scan_path),
                        "--planes-report", str(report_path),
                        "--planes-dir", str(planes_dir),
                        "--visualize",
                    ]
                )
            self.assertEqual(exit_code, EXIT_OK)
            self.assertEqual(len(calls), 1)
        finally:
            cli_module.o3d.visualization.draw_geometries = original


@unittest.skipUnless(
    REAL_PROCESSED_CLOUD_PATH.exists() and REAL_PLANES_REPORT_PATH.exists() and REAL_PLANES_DIR.is_dir(),
    "Real barracks scan, plane-detection report, and saved plane clouds not present locally.",
)
class TestRealBarracksRun(unittest.TestCase):
    def test_runs_with_approved_experimental_parameters(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_report = Path(tmp) / "barracks_dimension_candidates.json"
            result = run_cli(
                [
                    REAL_PROCESSED_CLOUD_PATH,
                    "--planes-report", REAL_PLANES_REPORT_PATH,
                    "--planes-dir", REAL_PLANES_DIR,
                    "--angle-tolerance-deg", "5",
                    "--min-overlap-fraction", "0.20",
                    "--min-support-fraction", "0.03",
                    "--min-separation-multiplier", "5",
                    "--report", out_report,
                ]
            )
            self.assertEqual(result.returncode, EXIT_OK, result.stderr)
            self.assertTrue(out_report.exists())
            with open(out_report, encoding="utf-8") as f:
                data = json.load(f)
            self.assertIn("candidate_count", data["summary"])
            self.assertIn("rejected_pair_count", data["summary"])
            # No ground truth for "the correct number of candidates" on
            # the real scan -- only structural well-formedness here, same
            # discipline as every prior milestone's real-scan test.
            for candidate in data["candidates"]:
                self.assertIn("fitted_plane_separation", candidate)
                self.assertEqual(candidate["endpoint_a"]["provenance"], "algorithmically_constructed")


if __name__ == "__main__":
    unittest.main()
