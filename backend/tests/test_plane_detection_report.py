"""Tests for geometry.plane_detection_report."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.multi_plane_detector import DetectedPlane, MultiPlaneDetectionResult  # noqa: E402
from geometry.plane_classifier import PlaneGeometryDescription  # noqa: E402
from geometry.plane_detection_report import (  # noqa: E402
    COORDINATE_UNITS_UNVERIFIED_NOTE,
    PLANE_NOT_VERIFIED_COMPONENT_NOTE,
    PlaneDetectionReportError,
    new_plane_detection_report,
    write_plane_detection_report,
)


def _make_plane(plane_index, inlier_count=10):
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(np.zeros((inlier_count, 3)))
    return DetectedPlane(
        plane_index=plane_index,
        plane_model=(0.0, 0.0, 1.0, 0.0),
        normal=(0.0, 0.0, 1.0),
        inlier_indices=list(range(inlier_count)),
        inlier_cloud=cloud,
        inlier_count=inlier_count,
        inlier_fraction_of_original=inlier_count / 1000.0,
        distance_threshold=0.02,
        ransac_n=3,
        num_iterations=500,
    )


def _make_result(num_planes=2, original_point_count=1000, unassigned_count=50):
    planes = [_make_plane(i) for i in range(num_planes)]
    unassigned_cloud = o3d.geometry.PointCloud()
    unassigned_cloud.points = o3d.utility.Vector3dVector(np.zeros((unassigned_count, 3)))
    return MultiPlaneDetectionResult(
        planes=planes,
        unassigned_indices=list(range(unassigned_count)),
        unassigned_cloud=unassigned_cloud,
        original_point_count=original_point_count,
        stopping_reason="plane_below_min_inlier_count",
        parameters={
            "distance_threshold": 0.02,
            "ransac_n": 3,
            "num_iterations": 500,
            "max_planes": None,
            "min_inlier_count": 5,
            "min_inlier_fraction": None,
            "min_remaining_points": None,
        },
    )


def _make_description(
    plane_index,
    rms_residual=0.001,
    inlier_count=10,
    inlier_fraction=0.01,
    classification="unclassified (no orientation reference supplied)",
):
    return PlaneGeometryDescription(
        plane_index=plane_index,
        normal=(0.0, 0.0, 1.0),
        centroid=(0.5, 0.5, 0.0),
        extent=(1.0, 1.0, 0.0),
        bounding_box_min=(0.0, 0.0, 0.0),
        bounding_box_max=(1.0, 1.0, 0.0),
        inlier_count=inlier_count,
        inlier_fraction_of_original=inlier_fraction,
        rms_residual=rms_residual,
        max_abs_residual=rms_residual * 2,
        classification=classification,
        classification_evidence={},
        up_axis_label=None,
    )


class TestBuildReport(unittest.TestCase):
    def test_descriptions_count_mismatch_raises(self):
        result = _make_result(num_planes=2)
        with self.assertRaises(PlaneDetectionReportError):
            new_plane_detection_report("scan.ply", result, [_make_description(0)])

    def test_descriptions_order_mismatch_raises(self):
        result = _make_result(num_planes=2)
        descriptions = [_make_description(1), _make_description(0)]
        with self.assertRaises(PlaneDetectionReportError):
            new_plane_detection_report("scan.ply", result, descriptions)

    def test_standing_notes_present(self):
        result = _make_result(num_planes=1)
        descriptions = [_make_description(0)]
        report = new_plane_detection_report("scan.ply", result, descriptions)
        self.assertIn(COORDINATE_UNITS_UNVERIFIED_NOTE, report.notes)
        self.assertIn(PLANE_NOT_VERIFIED_COMPONENT_NOTE, report.notes)

    def test_no_up_axis_adds_extra_note(self):
        result = _make_result(num_planes=1)
        descriptions = [_make_description(0)]
        report = new_plane_detection_report("scan.ply", result, descriptions, up_axis_label=None)
        self.assertTrue(any("No up_axis was supplied" in note for note in report.notes))

    def test_up_axis_given_omits_extra_note(self):
        result = _make_result(num_planes=1)
        descriptions = [_make_description(0)]
        report = new_plane_detection_report("scan.ply", result, descriptions, up_axis_label="+z")
        self.assertFalse(any("No up_axis was supplied" in note for note in report.notes))

    def test_to_dict_shape(self):
        result = _make_result(num_planes=2, original_point_count=1000, unassigned_count=50)
        descriptions = [_make_description(0, inlier_count=10), _make_description(1, inlier_count=20)]
        report = new_plane_detection_report("scan.ply", result, descriptions)
        data = report.to_dict()

        self.assertEqual(set(data.keys()), {"metadata", "parameters", "planes", "summary", "notes"})
        self.assertEqual(data["metadata"]["source_path"], "scan.ply")
        self.assertEqual(data["metadata"]["coordinate_units"], "unverified")
        self.assertEqual(len(data["planes"]), 2)
        self.assertEqual(data["summary"]["plane_count"], 2)
        self.assertEqual(data["summary"]["original_point_count"], 1000)
        self.assertEqual(data["summary"]["total_inlier_points"], 30)
        self.assertEqual(data["summary"]["unassigned_point_count"], 50)
        self.assertEqual(data["summary"]["stopping_reason"], "plane_below_min_inlier_count")

    def test_residual_warning_triggers_above_half_threshold(self):
        result = _make_result(num_planes=1)  # distance_threshold = 0.02
        descriptions = [_make_description(0, rms_residual=0.02, inlier_fraction=0.5)]
        report = new_plane_detection_report("scan.ply", result, descriptions)
        warnings = report.plane_entries[0]["warnings"]
        self.assertTrue(any("RMS residual" in w for w in warnings))

    def test_residual_warning_absent_when_small(self):
        result = _make_result(num_planes=1)
        descriptions = [_make_description(0, rms_residual=0.001, inlier_fraction=0.5)]
        report = new_plane_detection_report("scan.ply", result, descriptions)
        warnings = report.plane_entries[0]["warnings"]
        self.assertFalse(any("RMS residual" in w for w in warnings))

    def test_low_support_warning_triggers(self):
        result = _make_result(num_planes=1)
        descriptions = [_make_description(0, rms_residual=0.001, inlier_fraction=0.001)]
        report = new_plane_detection_report("scan.ply", result, descriptions)
        warnings = report.plane_entries[0]["warnings"]
        self.assertTrue(any("minor or possibly spurious" in w for w in warnings))

    def test_low_support_warning_absent_when_sufficient(self):
        result = _make_result(num_planes=1)
        descriptions = [_make_description(0, rms_residual=0.001, inlier_fraction=0.5)]
        report = new_plane_detection_report("scan.ply", result, descriptions)
        warnings = report.plane_entries[0]["warnings"]
        self.assertFalse(any("minor or possibly spurious" in w for w in warnings))


class TestWritePlaneDetectionReport(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.source_scan = self.tmp_path / "original.ply"
        self.source_scan.write_text("fake ply")

    def tearDown(self):
        self.tmp_dir.cleanup()

    def _report(self):
        result = _make_result(num_planes=1)
        descriptions = [_make_description(0)]
        return new_plane_detection_report(str(self.source_scan), result, descriptions)

    def test_writes_json_file(self):
        destination = self.tmp_path / "report.json"
        written = write_plane_detection_report(self._report(), destination, self.source_scan)
        self.assertTrue(written.exists())

    def test_refuses_to_overwrite_original_scan(self):
        with self.assertRaises(PlaneDetectionReportError):
            write_plane_detection_report(self._report(), self.source_scan, self.source_scan)

    def test_refuses_existing_file_without_overwrite(self):
        destination = self.tmp_path / "report.json"
        write_plane_detection_report(self._report(), destination, self.source_scan)
        with self.assertRaises(PlaneDetectionReportError):
            write_plane_detection_report(self._report(), destination, self.source_scan)

    def test_overwrite_flag_allows_replacing(self):
        destination = self.tmp_path / "report.json"
        write_plane_detection_report(self._report(), destination, self.source_scan)
        write_plane_detection_report(self._report(), destination, self.source_scan, overwrite=True)

    def test_refuses_directory_destination(self):
        with self.assertRaises(PlaneDetectionReportError):
            write_plane_detection_report(self._report(), self.tmp_path, self.source_scan)

    def test_creates_missing_parent_directory(self):
        destination = self.tmp_path / "nested" / "dir" / "report.json"
        written = write_plane_detection_report(self._report(), destination, self.source_scan)
        self.assertTrue(written.exists())

    def test_refuses_destination_inside_original_scans_dir(self):
        destination = self.tmp_path / "scans" / "original" / "report.json"
        with self.assertRaises(PlaneDetectionReportError):
            write_plane_detection_report(self._report(), destination, self.source_scan)


if __name__ == "__main__":
    unittest.main()
