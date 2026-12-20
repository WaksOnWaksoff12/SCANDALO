"""Tests for comparison.intake (JSON/CSV document-intake foundation)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from comparison.intake import (
    IntakeError,
    PdfSourceReference,
    load_design_dimensions,
    load_scan_measurement_associations,
)


class TestLoadDesignDimensionsJson(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_path = Path(self._tmp.name)

    def _write_json(self, name, payload):
        path = self.tmp_path / name
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        return path

    def test_loads_valid_records(self):
        path = self._write_json(
            "dims.json",
            [
                {
                    "dimension_id": "dim-1",
                    "value": 3.0,
                    "unit": "m",
                    "component_reference": "wall-A",
                    "source_drawing": "A-101.pdf",
                    "human_verified": True,
                }
            ],
        )
        dims = load_design_dimensions(path)
        self.assertEqual(len(dims), 1)
        self.assertTrue(dims[0].human_verified)

    def test_malformed_json_raises(self):
        path = self.tmp_path / "bad.json"
        path.write_text("{not valid json", encoding="utf-8")
        with self.assertRaises(IntakeError):
            load_design_dimensions(path)

    def test_non_array_json_raises(self):
        path = self._write_json("obj.json", {"not": "a list"})
        with self.assertRaises(IntakeError):
            load_design_dimensions(path)

    def test_missing_file_raises(self):
        with self.assertRaises(IntakeError):
            load_design_dimensions(self.tmp_path / "nope.json")

    def test_bad_record_names_index_in_error(self):
        path = self._write_json(
            "dims.json",
            [
                {
                    "dimension_id": "dim-1",
                    "value": 3.0,
                    "unit": "m",
                    "component_reference": "wall-A",
                    "source_drawing": "A-101.pdf",
                },
                {"dimension_id": "dim-2"},
            ],
        )
        with self.assertRaises(IntakeError) as ctx:
            load_design_dimensions(path)
        self.assertIn("record 1", str(ctx.exception))

    def test_unsupported_extension_raises(self):
        path = self.tmp_path / "dims.txt"
        path.write_text("x", encoding="utf-8")
        with self.assertRaises(IntakeError):
            load_design_dimensions(path)


class TestLoadDesignDimensionsCsv(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_path = Path(self._tmp.name)

    def test_loads_valid_csv_with_bool_coercion(self):
        path = self.tmp_path / "dims.csv"
        path.write_text(
            "dimension_id,value,unit,component_reference,source_drawing,human_verified\n"
            "dim-1,3.0,m,wall-A,A-101.pdf,true\n"
            "dim-2,1.5,mm,wall-B,A-102.pdf,false\n",
            encoding="utf-8",
        )
        dims = load_design_dimensions(path)
        self.assertEqual(len(dims), 2)
        self.assertTrue(dims[0].human_verified)
        self.assertFalse(dims[1].human_verified)
        self.assertEqual(dims[0].value, 3.0)

    def test_csv_metadata_column_parsed_as_json(self):
        path = self.tmp_path / "dims.csv"
        path.write_text(
            "dimension_id,value,unit,component_reference,source_drawing,metadata\n"
            'dim-1,3.0,m,wall-A,A-101.pdf,"{""sheet_note"": ""north wall""}"\n',
            encoding="utf-8",
        )
        dims = load_design_dimensions(path)
        self.assertEqual(dims[0].metadata["sheet_note"], "north wall")

    def test_csv_malformed_metadata_json_raises(self):
        path = self.tmp_path / "dims.csv"
        path.write_text(
            "dimension_id,value,unit,component_reference,source_drawing,metadata\n"
            'dim-1,3.0,m,wall-A,A-101.pdf,"{not valid"\n',
            encoding="utf-8",
        )
        with self.assertRaises(IntakeError):
            load_design_dimensions(path)


class TestLoadScanMeasurementAssociations(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_path = Path(self._tmp.name)

    def test_loads_valid_json_records(self):
        path = self.tmp_path / "assoc.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                [
                    {
                        "association_id": "assoc-1",
                        "design_dimension_id": "dim-1",
                        "scan_id": "scan-1",
                        "scan_distance": 1.5,
                        "human_confirmed": True,
                    }
                ],
                f,
            )
        associations = load_scan_measurement_associations(path)
        self.assertEqual(len(associations), 1)
        self.assertTrue(associations[0].human_confirmed)

    def test_csv_bool_and_numeric_coercion(self):
        path = self.tmp_path / "assoc.csv"
        path.write_text(
            "association_id,design_dimension_id,scan_id,scan_distance,human_confirmed,"
            "verified_unit,verified_scale_to_unit\n"
            "assoc-1,dim-1,scan-1,119.05,true,m,0.01\n",
            encoding="utf-8",
        )
        associations = load_scan_measurement_associations(path)
        self.assertTrue(associations[0].is_scale_verified)
        self.assertAlmostEqual(associations[0].verified_distance(), 1.1905)

    def test_csv_blank_optional_numeric_field_is_none(self):
        path = self.tmp_path / "assoc.csv"
        path.write_text(
            "association_id,design_dimension_id,scan_id,scan_distance,human_confirmed,measurement_uncertainty\n"
            "assoc-1,dim-1,scan-1,1.0,true,\n",
            encoding="utf-8",
        )
        associations = load_scan_measurement_associations(path)
        self.assertIsNone(associations[0].measurement_uncertainty)

    def test_bad_record_names_index_in_error(self):
        path = self.tmp_path / "assoc.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump([{"association_id": "assoc-1"}], f)
        with self.assertRaises(IntakeError) as ctx:
            load_scan_measurement_associations(path)
        self.assertIn("record 0", str(ctx.exception))

    def test_unsupported_extension_raises(self):
        path = self.tmp_path / "assoc.yaml"
        path.write_text("x", encoding="utf-8")
        with self.assertRaises(IntakeError):
            load_scan_measurement_associations(path)


class TestPdfSourceReference(unittest.TestCase):
    def test_is_a_plain_human_typed_record_not_a_parser(self):
        # This project installs no PDF-parsing dependency; confirm this
        # class only ever stores strings a human already typed in, with
        # no file I/O of its own.
        ref = PdfSourceReference(pdf_filename="A-101.pdf", page_or_sheet="A-101", note="north wall detail")
        self.assertEqual(ref.to_dict()["pdf_filename"], "A-101.pdf")
        self.assertFalse(hasattr(ref, "open"))
        self.assertFalse(hasattr(ref, "read"))


if __name__ == "__main__":
    unittest.main()
