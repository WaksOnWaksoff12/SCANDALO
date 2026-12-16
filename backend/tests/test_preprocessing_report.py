"""Tests for geometry.preprocessing_report."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.preprocessing_report import (  # noqa: E402
    COORDINATE_UNITS_UNVERIFIED_NOTE,
    PREPROCESSING_NOT_MEASUREMENT_GRADE_NOTE,
    PreprocessingReportError,
    new_preprocessing_report,
    record_stage,
    write_preprocessing_report,
)


def _make_cloud(num_points: int = 100) -> "o3d.geometry.PointCloud":
    rng = np.random.default_rng(1)
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(rng.random((num_points, 3)))
    return cloud


def _make_mesh() -> "o3d.geometry.TriangleMesh":
    return o3d.geometry.TriangleMesh.create_box(width=1.0, height=1.0, depth=1.0)


class TestRecordStage(unittest.TestCase):
    def test_mesh_to_point_cloud_counts_and_bounds(self):
        mesh = _make_mesh()
        cloud = _make_cloud(50)
        record = record_stage(
            "sample_mesh_to_point_cloud (uniform)",
            parameters={"requested_points": 50},
            geometry_before=mesh,
            geometry_after=cloud,
        )
        self.assertEqual(record.point_count_before, 8)  # box has 8 vertices
        self.assertEqual(record.point_count_after, 50)
        self.assertIsNotNone(record.bounding_box_before)
        self.assertIsNotNone(record.bounding_box_after)

    def test_point_cloud_to_point_cloud(self):
        before = _make_cloud(500)
        after = _make_cloud(200)
        record = record_stage(
            "downsample_point_cloud",
            parameters={"voxel_size": 0.1},
            geometry_before=before,
            geometry_after=after,
        )
        self.assertEqual(record.point_count_before, 500)
        self.assertEqual(record.point_count_after, 200)

    def test_none_geometry_gives_none_counts_and_bounds(self):
        record = record_stage("noop", geometry_before=None, geometry_after=None)
        self.assertIsNone(record.point_count_before)
        self.assertIsNone(record.point_count_after)
        self.assertIsNone(record.bounding_box_before)
        self.assertIsNone(record.bounding_box_after)

    def test_empty_cloud_gives_none_bounds_but_zero_count(self):
        empty = o3d.geometry.PointCloud()
        record = record_stage("noop", geometry_after=empty)
        self.assertEqual(record.point_count_after, 0)
        self.assertIsNone(record.bounding_box_after)

    def test_unsupported_geometry_type_raises(self):
        with self.assertRaises(PreprocessingReportError):
            record_stage("noop", geometry_before="not geometry")

    def test_attribute_notes_and_warnings_carried_through(self):
        record = record_stage(
            "sample",
            attribute_notes={"colors_carried_over": False},
            warnings=["texture color did not carry over"],
        )
        self.assertEqual(record.attribute_notes["colors_carried_over"], False)
        self.assertIn("texture color did not carry over", record.warnings)

    def test_to_dict_is_json_serializable_shape(self):
        record = record_stage(
            "sample",
            parameters={"n": 10},
            geometry_after=_make_cloud(10),
            warnings=["w1"],
        )
        d = record.to_dict()
        self.assertEqual(set(d.keys()), {
            "operation", "parameters", "point_count_before", "point_count_after",
            "bounding_box_before", "bounding_box_after", "attribute_notes", "warnings",
        })


class TestPreprocessingReport(unittest.TestCase):
    def test_new_report_has_standard_notes(self):
        report = new_preprocessing_report("scans/original/fake.obj")
        self.assertIn(COORDINATE_UNITS_UNVERIFIED_NOTE, report.notes)
        self.assertIn(PREPROCESSING_NOT_MEASUREMENT_GRADE_NOTE, report.notes)
        self.assertEqual(report.coordinate_units, "unverified")

    def test_add_stage_and_summary(self):
        report = new_preprocessing_report("scans/original/fake.obj")
        report.add_stage(record_stage("stage1", geometry_before=_make_cloud(100), geometry_after=_make_cloud(80)))
        report.add_stage(record_stage("stage2", geometry_before=_make_cloud(80), geometry_after=_make_cloud(50)))

        d = report.to_dict()
        self.assertEqual(d["summary"]["stage_count"], 2)
        self.assertEqual(d["summary"]["final_point_count"], 50)
        self.assertEqual(d["summary"]["total_points_removed_across_stages"], (100 - 80) + (80 - 50))

    def test_to_dict_grouped_shape(self):
        report = new_preprocessing_report("scans/original/fake.obj")
        d = report.to_dict()
        self.assertEqual(set(d.keys()), {"metadata", "stages", "summary", "notes"})
        self.assertEqual(d["metadata"]["source_path"], "scans/original/fake.obj")


class TestWritePreprocessingReport(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.source_scan = self.tmp_path / "original.obj"
        self.source_scan.write_text("fake obj")

    def tearDown(self):
        self.tmp_dir.cleanup()

    def _report(self):
        report = new_preprocessing_report(self.source_scan)
        report.add_stage(record_stage("stage1", geometry_after=_make_cloud(10)))
        return report

    def test_writes_json_file(self):
        destination = self.tmp_path / "report.json"
        written = write_preprocessing_report(self._report(), destination, self.source_scan)
        self.assertTrue(written.exists())

    def test_refuses_to_overwrite_original_scan(self):
        with self.assertRaises(PreprocessingReportError):
            write_preprocessing_report(self._report(), self.source_scan, self.source_scan)

    def test_refuses_existing_file_without_overwrite(self):
        destination = self.tmp_path / "report.json"
        write_preprocessing_report(self._report(), destination, self.source_scan)
        with self.assertRaises(PreprocessingReportError):
            write_preprocessing_report(self._report(), destination, self.source_scan)

    def test_overwrite_flag_allows_replacing(self):
        destination = self.tmp_path / "report.json"
        write_preprocessing_report(self._report(), destination, self.source_scan)
        write_preprocessing_report(self._report(), destination, self.source_scan, overwrite=True)

    def test_refuses_directory_destination(self):
        with self.assertRaises(PreprocessingReportError):
            write_preprocessing_report(self._report(), self.tmp_path, self.source_scan)

    def test_creates_missing_parent_directory(self):
        destination = self.tmp_path / "nested" / "dir" / "report.json"
        written = write_preprocessing_report(self._report(), destination, self.source_scan)
        self.assertTrue(written.exists())


if __name__ == "__main__":
    unittest.main()
