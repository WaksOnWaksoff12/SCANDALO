"""Tests for measurements.measurement_report."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from measurements.distance_measurement import measure_point_to_point  # noqa: E402
from measurements.measurement_point import point_from_coordinate  # noqa: E402
from measurements.measurement_quality import build_measurement_quality_report  # noqa: E402
from measurements.measurement_report import (  # noqa: E402
    MeasurementReportError,
    new_measurement_report,
    write_measurement_report,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def _build_report(source_path="scans/processed/synthetic.ply"):
    a = point_from_coordinate((0.0, 0.0, 0.0), source_path)
    b = point_from_coordinate((3.0, 4.0, 0.0), source_path)
    measurement = measure_point_to_point(a, b)
    quality = build_measurement_quality_report(measurement)
    return new_measurement_report(source_path, measurement, quality)


class TestNewMeasurementReport(unittest.TestCase):
    def test_builds_correct_dict_shape(self):
        report = _build_report()
        data = report.to_dict()
        self.assertEqual(data["metadata"]["source_path"], "scans/processed/synthetic.ply")
        self.assertEqual(data["metadata"]["coordinate_units"], "unverified")
        self.assertEqual(data["measurement"]["distance"], 5.0)
        self.assertEqual(data["measurement"]["delta"], [3.0, 4.0, 0.0])
        self.assertEqual(data["measurement"]["midpoint"], [1.5, 2.0, 0.0])
        self.assertIn("point_a", data["endpoints"])
        self.assertIn("point_b", data["endpoints"])
        self.assertIn("quality", data)
        self.assertIn("notes", data)
        self.assertGreaterEqual(len(data["notes"]), 4)

    def test_mismatched_measurement_and_quality_raises(self):
        a = point_from_coordinate((0.0, 0.0, 0.0), "cloud")
        b = point_from_coordinate((3.0, 4.0, 0.0), "cloud")
        measurement = measure_point_to_point(a, b)

        other_a = point_from_coordinate((0.0, 0.0, 0.0), "cloud")
        other_b = point_from_coordinate((1.0, 0.0, 0.0), "cloud")
        other_measurement = measure_point_to_point(other_a, other_b)
        mismatched_quality = build_measurement_quality_report(other_measurement)

        with self.assertRaises(MeasurementReportError):
            new_measurement_report("cloud", measurement, mismatched_quality)

    def test_wrong_type_measurement_raises(self):
        quality = build_measurement_quality_report(
            measure_point_to_point(
                point_from_coordinate((0.0, 0.0, 0.0), "cloud"),
                point_from_coordinate((1.0, 0.0, 0.0), "cloud"),
            )
        )
        with self.assertRaises(MeasurementReportError):
            new_measurement_report("cloud", "not a measurement", quality)

    def test_wrong_type_quality_raises(self):
        measurement = measure_point_to_point(
            point_from_coordinate((0.0, 0.0, 0.0), "cloud"),
            point_from_coordinate((1.0, 0.0, 0.0), "cloud"),
        )
        with self.assertRaises(MeasurementReportError):
            new_measurement_report("cloud", measurement, "not a quality report")


class TestWriteMeasurementReport(unittest.TestCase):
    def test_writes_and_round_trips(self):
        report = _build_report()
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "measurement.json"
            written = write_measurement_report(report, destination, "scans/processed/synthetic.ply")
            self.assertEqual(written, destination)
            self.assertTrue(destination.exists())
            with open(destination, encoding="utf-8") as f:
                data = json.load(f)
            self.assertEqual(data["measurement"]["distance"], 5.0)

    def test_creates_parent_directories(self):
        report = _build_report()
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "nested" / "dir" / "measurement.json"
            write_measurement_report(report, destination, "scans/processed/synthetic.ply")
            self.assertTrue(destination.exists())

    def test_refuses_to_overwrite_without_flag(self):
        report = _build_report()
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "measurement.json"
            write_measurement_report(report, destination, "scans/processed/synthetic.ply")
            with self.assertRaises(MeasurementReportError):
                write_measurement_report(report, destination, "scans/processed/synthetic.ply")

    def test_overwrite_flag_allows_replace(self):
        report = _build_report()
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "measurement.json"
            write_measurement_report(report, destination, "scans/processed/synthetic.ply")
            written = write_measurement_report(
                report, destination, "scans/processed/synthetic.ply", overwrite=True
            )
            self.assertEqual(written, destination)

    def test_refuses_destination_same_as_source(self):
        report = _build_report()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.ply"
            source.write_text("not a real ply, just needs to exist for resolve()")
            with self.assertRaises(MeasurementReportError):
                write_measurement_report(report, source, source)

    def test_refuses_scans_original_directory(self):
        report = _build_report()
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "scans" / "original" / "measurement.json"
            with self.assertRaises(MeasurementReportError):
                write_measurement_report(report, destination, "scans/processed/synthetic.ply")

    def test_refuses_directory_destination(self):
        report = _build_report()
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp)  # a directory, not a file
            with self.assertRaises(MeasurementReportError):
                write_measurement_report(report, destination, "scans/processed/synthetic.ply")

    def test_wrong_type_report_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "measurement.json"
            with self.assertRaises(MeasurementReportError):
                write_measurement_report("not a report", destination, "scans/processed/synthetic.ply")


if __name__ == "__main__":
    unittest.main()
