"""Tests for cli_compare_dimensions (Virgin 11 CLI)."""

from __future__ import annotations

import json
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from cli_compare_dimensions import EXIT_LOAD_ERROR, EXIT_OK, run


class TestCliCompareDimensions(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_path = Path(self._tmp.name)

        self.dimensions_path = self.tmp_path / "dimensions.json"
        with open(self.dimensions_path, "w", encoding="utf-8") as f:
            json.dump(
                [
                    {
                        "dimension_id": "dim-1",
                        "value": 3.0,
                        "unit": "m",
                        "component_reference": "wall-A",
                        "source_drawing": "A-101.pdf",
                        "project_reference": "proj-1",
                    }
                ],
                f,
            )

        self.associations_path = self.tmp_path / "associations.json"
        with open(self.associations_path, "w", encoding="utf-8") as f:
            json.dump(
                [
                    {
                        "association_id": "assoc-1",
                        "design_dimension_id": "dim-1",
                        "scan_id": "scan-1",
                        "scan_distance": 2.98,
                        "human_confirmed": True,
                        "project_reference": "proj-1",
                        "verified_unit": "m",
                        "verified_scale_to_unit": 1.0,
                    }
                ],
                f,
            )

        self.tolerances_path = self.tmp_path / "tolerances.json"
        with open(self.tolerances_path, "w", encoding="utf-8") as f:
            json.dump({"dim-1": {"value": 0.05, "unit": "m"}}, f)

    def test_run_without_tolerances_reports_indeterminate(self):
        with patch("sys.stdout", new_callable=StringIO) as stdout:
            exit_code = run([str(self.dimensions_path), str(self.associations_path)])
        self.assertEqual(exit_code, EXIT_OK)
        self.assertIn("indeterminate=1", stdout.getvalue())

    def test_run_with_tolerances_reports_pass(self):
        with patch("sys.stdout", new_callable=StringIO) as stdout:
            exit_code = run(
                [
                    str(self.dimensions_path),
                    str(self.associations_path),
                    "--tolerances",
                    str(self.tolerances_path),
                ]
            )
        self.assertEqual(exit_code, EXIT_OK)
        self.assertIn("pass=1", stdout.getvalue())

    def test_unknown_design_dimension_reference_is_load_error(self):
        associations_path = self.tmp_path / "bad_associations.json"
        with open(associations_path, "w", encoding="utf-8") as f:
            json.dump(
                [
                    {
                        "association_id": "assoc-1",
                        "design_dimension_id": "dim-DOES-NOT-EXIST",
                        "scan_id": "scan-1",
                        "scan_distance": 2.98,
                        "human_confirmed": True,
                    }
                ],
                f,
            )
        with patch("sys.stderr", new_callable=StringIO):
            exit_code = run([str(self.dimensions_path), str(associations_path)])
        self.assertEqual(exit_code, EXIT_LOAD_ERROR)

    def test_malformed_dimensions_file_is_load_error(self):
        bad_path = self.tmp_path / "bad.json"
        bad_path.write_text("{not valid", encoding="utf-8")
        with patch("sys.stderr", new_callable=StringIO):
            exit_code = run([str(bad_path), str(self.associations_path)])
        self.assertEqual(exit_code, EXIT_LOAD_ERROR)

    def test_writes_json_and_csv_reports(self):
        report_json = self.tmp_path / "report.json"
        report_csv = self.tmp_path / "report.csv"
        with patch("sys.stdout", new_callable=StringIO):
            exit_code = run(
                [
                    str(self.dimensions_path),
                    str(self.associations_path),
                    "--tolerances",
                    str(self.tolerances_path),
                    "--report-json",
                    str(report_json),
                    "--report-csv",
                    str(report_csv),
                ]
            )
        self.assertEqual(exit_code, EXIT_OK)
        self.assertTrue(report_json.exists())
        self.assertTrue(report_csv.exists())
        with open(report_json, "r", encoding="utf-8") as f:
            payload = json.load(f)
        self.assertEqual(payload["summary"]["pass"], 1)


if __name__ == "__main__":
    unittest.main()
