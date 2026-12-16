"""Tests for geometry.report."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

import open3d as o3d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.report import ReportWriteError, write_report  # noqa: E402
from geometry.scan_inspector import inspect_scan  # noqa: E402
from geometry.scan_loader import GeometryType, LoadedScan  # noqa: E402


def _synthetic_mesh_result(source_path: Path):
    mesh = o3d.geometry.TriangleMesh.create_box(width=2.0, height=3.0, depth=4.0)
    mesh.compute_vertex_normals()
    loaded = LoadedScan(path=source_path, geometry_type=GeometryType.MESH, geometry=mesh)
    return inspect_scan(loaded)


class TestWriteReportValidJson(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.source_path = self.tmp_path / "synthetic_box.obj"
        self.source_path.write_text("# placeholder source file, not real OBJ content\n")
        self.result = _synthetic_mesh_result(self.source_path)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_writes_valid_json_with_expected_structure(self):
        destination = self.tmp_path / "report.json"
        written_path = write_report(self.result, destination)

        self.assertEqual(written_path, destination)
        self.assertTrue(destination.exists())

        with open(destination, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.assertIn("metadata", data)
        self.assertEqual(data["metadata"]["source_filename"], "synthetic_box.obj")
        self.assertEqual(data["metadata"]["source_format"], "obj")
        self.assertEqual(data["metadata"]["geometry_type"], "mesh")

        self.assertEqual(data["counts"]["vertex_count"], 8)
        self.assertEqual(data["counts"]["triangle_count"], 12)
        self.assertTrue(data["attributes"]["has_vertex_normals"])
        self.assertEqual(data["coordinate_units"], "unverified")
        self.assertIsInstance(data["warnings"], list)
        self.assertIsInstance(data["notes"], list)
        self.assertTrue(any("NOT a validated physical dimension" in n for n in data["notes"]))

    def test_preserves_numeric_precision_of_bounding_box(self):
        destination = self.tmp_path / "report.json"
        write_report(self.result, destination)

        with open(destination, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.assertEqual(data["bounding_box"]["min"], [0.0, 0.0, 0.0])
        self.assertEqual(data["bounding_box"]["max"], [2.0, 3.0, 4.0])
        self.assertEqual(data["bounding_box"]["extent"], [2.0, 3.0, 4.0])


class TestWriteReportDirectoryHandling(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.source_path = self.tmp_path / "synthetic_box.obj"
        self.source_path.write_text("placeholder")
        self.result = _synthetic_mesh_result(self.source_path)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_creates_missing_destination_directories(self):
        destination = self.tmp_path / "nested" / "deeper" / "report.json"
        self.assertFalse(destination.parent.exists())

        write_report(self.result, destination)

        self.assertTrue(destination.exists())

    def test_destination_that_is_a_directory_raises(self):
        existing_dir = self.tmp_path / "report.json"
        existing_dir.mkdir()

        with self.assertRaises(ReportWriteError):
            write_report(self.result, existing_dir)


class TestWriteReportOverwriteProtection(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.source_path = self.tmp_path / "synthetic_box.obj"
        self.source_path.write_text("placeholder")
        self.result = _synthetic_mesh_result(self.source_path)
        self.destination = self.tmp_path / "report.json"
        write_report(self.result, self.destination)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_refuses_to_overwrite_without_explicit_flag(self):
        with self.assertRaises(ReportWriteError):
            write_report(self.result, self.destination, overwrite=False)

    def test_overwrites_when_explicitly_requested(self):
        # Should not raise.
        written_path = write_report(self.result, self.destination, overwrite=True)
        self.assertEqual(written_path, self.destination)


class TestWriteReportInvalidDestination(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_refuses_to_use_source_file_as_destination(self):
        source_path = self.tmp_path / "scan.obj"
        source_path.write_text("placeholder")
        result = _synthetic_mesh_result(source_path)

        with self.assertRaises(ReportWriteError):
            write_report(result, source_path)


class TestWriteReportPreservesSourceFile(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.source_path = self.tmp_path / "synthetic_box.obj"
        self.source_path.write_bytes(b"placeholder source bytes, not real OBJ content\n")
        self.result = _synthetic_mesh_result(self.source_path)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def _hash(self, path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def test_source_file_unchanged_after_writing_report(self):
        before_hash = self._hash(self.source_path)

        write_report(self.result, self.tmp_path / "report.json")

        after_hash = self._hash(self.source_path)
        self.assertEqual(before_hash, after_hash)


if __name__ == "__main__":
    unittest.main()
