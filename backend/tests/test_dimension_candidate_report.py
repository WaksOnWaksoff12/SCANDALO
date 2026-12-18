"""Tests for geometry.dimension_candidate_report (Virgin 6, Stage 6B)."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import open3d as o3d  # noqa: E402

from geometry.dimension_candidate_report import (  # noqa: E402
    DimensionCandidateReportError,
    compute_consumed_artifact_hashes,
    compute_file_sha256,
    find_staleness_mismatches,
    new_dimension_candidate_report,
    write_dimension_candidate_report,
)
from geometry.dimension_candidates import find_dimension_candidates  # noqa: E402
from measurements.plane_snapping import PlaneCorrespondence  # noqa: E402


def _grid_points(center, u_axis, v_axis, u_range, v_range, num=5):
    center = np.array(center, dtype=float)
    u_axis = np.array(u_axis, dtype=float)
    v_axis = np.array(v_axis, dtype=float)
    us = np.linspace(-u_range, u_range, num)
    vs = np.linspace(-v_range, v_range, num)
    return np.array([center + uu * u_axis + vv * v_axis for uu in us for vv in vs])


def _make_correspondence(plane_index, points, normal, support_fraction=0.5):
    centroid = points.mean(axis=0)
    footprint_diagonal = float(np.linalg.norm(points.max(axis=0) - points.min(axis=0)))
    return PlaneCorrespondence(
        plane_index=plane_index,
        derived_centroid=tuple(float(v) for v in centroid),
        derived_normal=tuple(float(v) for v in normal),
        angle_to_reported_normal_deg=0.0,
        plane_cloud_point_count=len(points),
        plane_footprint_diagonal=footprint_diagonal,
        reported_rms_residual=0.001,
        reported_max_abs_residual=0.003,
        reported_inlier_fraction_of_original=support_fraction,
        reported_classification="unclassified (no orientation reference supplied)",
    )


def _make_detection_result():
    points_a = _grid_points((0, 0, 0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
    points_b = _grid_points((0, 0, 1.0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
    corr_a = _make_correspondence(0, points_a, (0, 0, 1))
    corr_b = _make_correspondence(1, points_b, (0, 0, 1))
    clouds = {
        0: _cloud(points_a),
        1: _cloud(points_b),
    }
    return find_dimension_candidates([corr_a, corr_b], clouds, distance_threshold=0.02)


def _cloud(points):
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(points)
    return cloud


class TestComputeFileSha256(unittest.TestCase):
    def test_matches_an_independent_hashlib_computation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.bin"
            content = b"SCANDALO Virgin 6 staleness-check sample content"
            path.write_bytes(content)
            self.assertEqual(compute_file_sha256(path), hashlib.sha256(content).hexdigest())

    def test_different_content_gives_different_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path_a = Path(tmp) / "a.bin"
            path_b = Path(tmp) / "b.bin"
            path_a.write_bytes(b"hello")
            path_b.write_bytes(b"world")
            self.assertNotEqual(compute_file_sha256(path_a), compute_file_sha256(path_b))

    def test_missing_file_raises(self):
        with self.assertRaises(DimensionCandidateReportError):
            compute_file_sha256(Path(tempfile.gettempdir()) / "does_not_exist_scandalo.bin")


class TestComputeConsumedArtifactHashes(unittest.TestCase):
    def test_shape_and_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            report_path = tmp_path / "planes.json"
            plane_0 = tmp_path / "plane_00.ply"
            plane_1 = tmp_path / "plane_01.ply"
            report_path.write_text("{}")
            plane_0.write_bytes(b"plane0")
            plane_1.write_bytes(b"plane1")

            hashes = compute_consumed_artifact_hashes(report_path, {0: plane_0, 1: plane_1})
            self.assertEqual(hashes["plane_report_sha256"], compute_file_sha256(report_path))
            self.assertEqual(hashes["plane_cloud_sha256"]["0"], compute_file_sha256(plane_0))
            self.assertEqual(hashes["plane_cloud_sha256"]["1"], compute_file_sha256(plane_1))


class TestNewDimensionCandidateReport(unittest.TestCase):
    def setUp(self):
        self.detection_result = _make_detection_result()
        self.artifact_hashes = {
            "plane_report_sha256": "a" * 64,
            "plane_cloud_sha256": {"0": "b" * 64, "1": "c" * 64},
        }

    def test_builds_report_with_expected_summary(self):
        report = new_dimension_candidate_report(
            "scans/processed/barracks_cloud.ply",
            "scans/processed/barracks_planes.json",
            "scans/processed/barracks_planes",
            self.detection_result,
            self.artifact_hashes,
        )
        data = report.to_dict()
        self.assertEqual(data["summary"]["candidate_count"], 1)
        self.assertEqual(data["summary"]["rejected_pair_count"], 0)
        self.assertEqual(data["metadata"]["coordinate_units"], "unverified")
        self.assertEqual(data["metadata"]["artifact_hashes"], self.artifact_hashes)
        self.assertIn("generated_at", data["metadata"])

    def test_candidate_field_is_named_fitted_plane_separation(self):
        report = new_dimension_candidate_report(
            "scan.ply", "report.json", "planes/", self.detection_result, self.artifact_hashes
        )
        data = report.to_dict()
        self.assertIn("fitted_plane_separation", data["candidates"][0])
        self.assertNotIn("distance", data["candidates"][0])

    def test_endpoint_provenance_is_algorithmically_constructed(self):
        report = new_dimension_candidate_report(
            "scan.ply", "report.json", "planes/", self.detection_result, self.artifact_hashes
        )
        data = report.to_dict()
        self.assertEqual(data["candidates"][0]["endpoint_a"]["provenance"], "algorithmically_constructed")

    def test_notes_cover_every_required_integrity_point(self):
        report = new_dimension_candidate_report(
            "scan.ply", "report.json", "planes/", self.detection_result, self.artifact_hashes
        )
        joined_notes = " ".join(report.to_dict()["notes"]).lower()
        for required_phrase in (
            "unverified",
            "not a validated physical dimension",
            "algorithmically constructed",
            "not a calibrated",
            "no ai model",
            "sha-256",
            "never silently dropped",
        ):
            self.assertIn(required_phrase, joined_notes)

    def test_rejects_wrong_detection_result_type(self):
        with self.assertRaises(DimensionCandidateReportError):
            new_dimension_candidate_report(
                "scan.ply", "report.json", "planes/", "not a result", self.artifact_hashes
            )

    def test_rejects_malformed_artifact_hashes(self):
        with self.assertRaises(DimensionCandidateReportError):
            new_dimension_candidate_report(
                "scan.ply", "report.json", "planes/", self.detection_result, {"wrong": "shape"}
            )


class TestWriteDimensionCandidateReport(unittest.TestCase):
    def setUp(self):
        self.detection_result = _make_detection_result()
        self.artifact_hashes = {
            "plane_report_sha256": "a" * 64,
            "plane_cloud_sha256": {"0": "b" * 64},
        }
        self.report = new_dimension_candidate_report(
            "scan.ply", "report.json", "planes/", self.detection_result, self.artifact_hashes
        )

    def test_writes_and_round_trips_through_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "out" / "candidates.json"
            written = write_dimension_candidate_report(self.report, destination, "scan.ply")
            self.assertEqual(written, destination)
            with open(destination, encoding="utf-8") as f:
                data = json.load(f)
            self.assertEqual(data["summary"]["candidate_count"], 1)

    def test_refuses_to_overwrite_without_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "candidates.json"
            write_dimension_candidate_report(self.report, destination, "scan.ply")
            with self.assertRaises(DimensionCandidateReportError):
                write_dimension_candidate_report(self.report, destination, "scan.ply")
            write_dimension_candidate_report(self.report, destination, "scan.ply", overwrite=True)

    def test_refuses_destination_inside_original_scans_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "scans" / "original" / "candidates.json"
            with self.assertRaises(DimensionCandidateReportError):
                write_dimension_candidate_report(self.report, destination, "scan.ply")

    def test_refuses_to_write_over_the_source_scan_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            scan_path = Path(tmp) / "scan.ply"
            scan_path.write_bytes(b"not really a ply")
            with self.assertRaises(DimensionCandidateReportError):
                write_dimension_candidate_report(self.report, scan_path, scan_path)


class TestFindStalenessMismatches(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.report_path = self.tmp_path / "barracks_planes.json"
        self.planes_dir = self.tmp_path / "barracks_planes"
        self.planes_dir.mkdir()
        self.report_path.write_text('{"planes": []}')
        (self.planes_dir / "plane_00.ply").write_bytes(b"plane zero contents")
        (self.planes_dir / "plane_01.ply").write_bytes(b"plane one contents")

        self.artifact_hashes = compute_consumed_artifact_hashes(
            self.report_path,
            {0: self.planes_dir / "plane_00.ply", 1: self.planes_dir / "plane_01.ply"},
        )
        self.report_dict = {"metadata": {"artifact_hashes": self.artifact_hashes}}

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_no_mismatches_when_nothing_has_changed(self):
        mismatches = find_staleness_mismatches(self.report_dict, self.report_path, self.planes_dir)
        self.assertEqual(mismatches, [])

    def test_detects_a_changed_plane_cloud(self):
        (self.planes_dir / "plane_00.ply").write_bytes(b"different contents now")
        mismatches = find_staleness_mismatches(self.report_dict, self.report_path, self.planes_dir)
        self.assertEqual(len(mismatches), 1)
        self.assertIn("plane_00.ply", mismatches[0])

    def test_detects_a_changed_plane_report(self):
        self.report_path.write_text('{"planes": ["changed"]}')
        mismatches = find_staleness_mismatches(self.report_dict, self.report_path, self.planes_dir)
        self.assertEqual(len(mismatches), 1)
        self.assertIn("plane-detection report", mismatches[0])

    def test_detects_a_missing_plane_cloud(self):
        (self.planes_dir / "plane_01.ply").unlink()
        mismatches = find_staleness_mismatches(self.report_dict, self.report_path, self.planes_dir)
        self.assertEqual(len(mismatches), 1)
        self.assertIn("no longer exists", mismatches[0])

    def test_detects_multiple_mismatches_at_once(self):
        (self.planes_dir / "plane_00.ply").write_bytes(b"changed")
        (self.planes_dir / "plane_01.ply").write_bytes(b"also changed")
        mismatches = find_staleness_mismatches(self.report_dict, self.report_path, self.planes_dir)
        self.assertEqual(len(mismatches), 2)

    def test_raises_on_malformed_report_dict(self):
        with self.assertRaises(DimensionCandidateReportError):
            find_staleness_mismatches({"no_metadata_here": True}, self.report_path, self.planes_dir)


if __name__ == "__main__":
    unittest.main()
