"""Tests for comparison.comparison_report."""

from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

from comparison.comparison_report import (
    ComparisonReportError,
    build_report,
    write_comparison_report_csv,
    write_comparison_report_json,
)
from comparison.deviation_engine import Tolerance, compare
from comparison.design_dimension import new_design_dimension
from comparison.scan_measurement_association import new_scan_measurement_association


def _passing_result():
    dimension = new_design_dimension("dim-1", 3.0, "m", "wall-A", "A-101.pdf")
    association = new_scan_measurement_association(
        "assoc-1", "dim-1", "scan-1", 2.98, True, verified_unit="m", verified_scale_to_unit=1.0
    )
    return compare(dimension, association, Tolerance(0.05, "m"))


def _indeterminate_result():
    dimension = new_design_dimension("dim-2", 1.0, "m", "wall-B", "A-102.pdf")
    association = new_scan_measurement_association("assoc-2", "dim-2", "scan-1", 1.0, False)
    return compare(dimension, association, None)


class TestBuildReport(unittest.TestCase):
    def test_summary_counts(self):
        report = build_report([_passing_result(), _indeterminate_result()])
        self.assertEqual(report.summary_counts, {"pass": 1, "fail": 0, "indeterminate": 1})

    def test_to_dict_shape(self):
        report = build_report([_passing_result()], metadata={"project": "test"})
        payload = report.to_dict()
        self.assertEqual(payload["metadata"]["project"], "test")
        self.assertEqual(len(payload["results"]), 1)
        self.assertIn("summary", payload)

    def test_to_csv_rows_flattens_tolerance(self):
        report = build_report([_passing_result()])
        rows = report.to_csv_rows()
        self.assertEqual(rows[0]["tolerance_value"], 0.05)
        self.assertEqual(rows[0]["tolerance_unit"], "m")

    def test_to_csv_rows_handles_missing_tolerance(self):
        report = build_report([_indeterminate_result()])
        rows = report.to_csv_rows()
        self.assertIsNone(rows[0]["tolerance_value"])
        self.assertIsNone(rows[0]["tolerance_unit"])

    def test_to_csv_rows_preserve_source_references(self):
        # Audit finding, final four-checkpoint review item 8: the report
        # must stay traceable to its drawing/scan on its own, not only
        # via the design_dimension_id/association_id join keys.
        report = build_report([_passing_result()])
        rows = report.to_csv_rows()
        self.assertEqual(rows[0]["component_reference"], "wall-A")
        self.assertEqual(rows[0]["source_drawing"], "A-101.pdf")
        self.assertEqual(rows[0]["scan_id"], "scan-1")

    def test_to_dict_preserves_source_references(self):
        report = build_report([_passing_result()])
        payload = report.to_dict()
        self.assertEqual(payload["results"][0]["component_reference"], "wall-A")
        self.assertEqual(payload["results"][0]["source_drawing"], "A-101.pdf")
        self.assertEqual(payload["results"][0]["scan_id"], "scan-1")


class TestWriteReport(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_path = Path(self._tmp.name)

    def test_write_json(self):
        report = build_report([_passing_result()])
        destination = self.tmp_path / "report.json"
        written = write_comparison_report_json(report, destination)
        self.assertEqual(written, destination)
        with open(destination, "r", encoding="utf-8") as f:
            payload = json.load(f)
        self.assertEqual(payload["summary"]["pass"], 1)

    def test_write_json_refuses_overwrite_by_default(self):
        report = build_report([_passing_result()])
        destination = self.tmp_path / "report.json"
        write_comparison_report_json(report, destination)
        with self.assertRaises(ComparisonReportError):
            write_comparison_report_json(report, destination)

    def test_write_json_overwrite_true_succeeds(self):
        report = build_report([_passing_result()])
        destination = self.tmp_path / "report.json"
        write_comparison_report_json(report, destination)
        write_comparison_report_json(report, destination, overwrite=True)

    def test_write_json_destination_is_directory_raises(self):
        report = build_report([_passing_result()])
        destination = self.tmp_path / "a_directory"
        destination.mkdir()
        with self.assertRaises(ComparisonReportError):
            write_comparison_report_json(report, destination)

    def test_write_csv(self):
        report = build_report([_passing_result(), _indeterminate_result()])
        destination = self.tmp_path / "report.csv"
        written = write_comparison_report_csv(report, destination)
        with open(written, "r", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["outcome"], "pass")
        self.assertEqual(rows[1]["outcome"], "indeterminate")

    def test_write_csv_refuses_overwrite_by_default(self):
        report = build_report([_passing_result()])
        destination = self.tmp_path / "report.csv"
        write_comparison_report_csv(report, destination)
        with self.assertRaises(ComparisonReportError):
            write_comparison_report_csv(report, destination)


if __name__ == "__main__":
    unittest.main()
