"""Tests for ai.dataset_report."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.annotation_validation import validate_annotations  # noqa: E402
from ai.dataset_manifest import DatasetImage, new_manifest, validate_manifest  # noqa: E402
from ai.dataset_report import (  # noqa: E402
    DatasetReportError,
    new_dataset_report,
    write_dataset_report,
)
from ai.dataset_split import plan_leakage_safe_split  # noqa: E402
from ai.session_tracking import summarize_sessions  # noqa: E402


class TestNewDatasetReport(unittest.TestCase):
    def test_pre_populated_with_standing_notes(self):
        report = new_dataset_report("m.json", "/root", ["wall", "door"])
        self.assertEqual(len(report.notes), 3)
        joined = " ".join(report.notes)
        self.assertIn("fabricate", joined.lower())
        self.assertIn("3d", joined.lower())
        self.assertIn("accuracy", joined.lower())

    def test_to_dict_with_no_sub_results_is_still_well_formed(self):
        report = new_dataset_report("m.json", "/root", ["wall"])
        d = report.to_dict()
        self.assertIsNone(d["manifest_validation"])
        self.assertIsNone(d["annotation_validation"])
        self.assertIsNone(d["split_plan"])
        self.assertEqual(d["session_summaries"], [])


class TestWriteDatasetReport(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.root = Path(self.tmpdir.name)

    def test_write_then_read_back_as_json(self):
        report = new_dataset_report("m.json", str(self.root), ["wall"])
        dest = self.root / "report.json"
        write_dataset_report(report, dest)
        with open(dest, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["metadata"]["class_names"], ["wall"])

    def test_refuses_overwrite_without_flag(self):
        report = new_dataset_report("m.json", str(self.root), ["wall"])
        dest = self.root / "report.json"
        write_dataset_report(report, dest)
        with self.assertRaises(DatasetReportError):
            write_dataset_report(report, dest)

    def test_overwrite_true_succeeds(self):
        report = new_dataset_report("m.json", str(self.root), ["wall"])
        dest = self.root / "report.json"
        write_dataset_report(report, dest)
        write_dataset_report(report, dest, overwrite=True)

    def test_refuses_raw_sessions_dir(self):
        report = new_dataset_report("m.json", str(self.root), ["wall"])
        dest = self.root / "datasets" / "sessions" / "s1" / "report.json"
        with self.assertRaises(DatasetReportError):
            write_dataset_report(report, dest)

    def test_refuses_directory_destination(self):
        report = new_dataset_report("m.json", str(self.root), ["wall"])
        with self.assertRaises(DatasetReportError):
            write_dataset_report(report, self.root)


class TestFullyAssembledReport(unittest.TestCase):
    """End-to-end: build every sub-result on a tiny synthetic manifest and
    confirm the assembled report serializes without error."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.root = Path(self.tmpdir.name)
        (self.root / "s1").mkdir()
        (self.root / "s1" / "a.jpg").write_bytes(b"img")
        (self.root / "s1" / "a.txt").write_text("0 0.5 0.5 0.2 0.2\n", encoding="utf-8")

    def test_assembled_report_round_trips_through_json(self):
        manifest = new_manifest([DatasetImage(image_path="s1/a.jpg", session_id="s1", label_path="s1/a.txt")])
        manifest_result = validate_manifest(manifest, self.root)
        annotation_result = validate_annotations(manifest, ["wall"], self.root)
        session_summaries = summarize_sessions(manifest)
        split_plan = plan_leakage_safe_split(manifest_result.session_ids, seed=0)

        report = new_dataset_report("manifest.json", str(self.root), ["wall"])
        report.manifest_result = manifest_result
        report.annotation_result = annotation_result
        report.session_summaries = list(session_summaries)
        report.split_plan = split_plan

        dest = self.root / "report.json"
        write_dataset_report(report, dest)
        with open(dest, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.assertTrue(data["manifest_validation"]["is_clean"])
        self.assertEqual(data["annotation_validation"]["total_boxes"], 1)
        self.assertEqual(len(data["session_summaries"]), 1)
        self.assertIn("train", data["split_plan"]["assignments"].values())


if __name__ == "__main__":
    unittest.main()
