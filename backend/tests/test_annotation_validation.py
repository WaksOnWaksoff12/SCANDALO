"""Tests for ai.annotation_validation."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.annotation_validation import (  # noqa: E402
    AnnotationParseError,
    parse_yolo_label_file,
    validate_annotations,
    validate_label_file,
)
from ai.dataset_manifest import DatasetImage, new_manifest  # noqa: E402

CLASS_NAMES = ["wall", "door", "window"]


class TestParseYoloLabelFile(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.root = Path(self.tmpdir.name)

    def _write(self, text: str) -> Path:
        path = self.root / "label.txt"
        path.write_text(text, encoding="utf-8")
        return path

    def test_parses_valid_lines(self):
        path = self._write("0 0.5 0.5 0.2 0.3\n1 0.1 0.1 0.05 0.05\n")
        boxes = parse_yolo_label_file(path)
        self.assertEqual(len(boxes), 2)
        self.assertEqual(boxes[0].class_id, 0)
        self.assertAlmostEqual(boxes[0].center_x, 0.5)

    def test_empty_file_parses_to_no_boxes(self):
        path = self._write("")
        self.assertEqual(parse_yolo_label_file(path), [])

    def test_blank_lines_are_skipped(self):
        path = self._write("0 0.5 0.5 0.2 0.3\n\n\n1 0.1 0.1 0.05 0.05\n")
        self.assertEqual(len(parse_yolo_label_file(path)), 2)

    def test_wrong_field_count_raises(self):
        path = self._write("0 0.5 0.5 0.2\n")
        with self.assertRaises(AnnotationParseError):
            parse_yolo_label_file(path)

    def test_non_numeric_field_raises(self):
        path = self._write("0 0.5 abc 0.2 0.3\n")
        with self.assertRaises(AnnotationParseError):
            parse_yolo_label_file(path)

    def test_non_integer_class_id_raises(self):
        path = self._write("0.5 0.5 0.5 0.2 0.3\n")
        with self.assertRaises(AnnotationParseError):
            parse_yolo_label_file(path)


class TestValidateLabelFile(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.root = Path(self.tmpdir.name)

    def _write(self, text: str) -> Path:
        path = self.root / "label.txt"
        path.write_text(text, encoding="utf-8")
        return path

    def test_clean_file_is_clean(self):
        path = self._write("0 0.5 0.5 0.2 0.3\n")
        result = validate_label_file(path, CLASS_NAMES)
        self.assertTrue(result.is_clean)
        self.assertEqual(len(result.boxes), 1)

    def test_empty_file_is_clean_and_flagged_empty(self):
        path = self._write("")
        result = validate_label_file(path, CLASS_NAMES)
        self.assertTrue(result.is_clean)
        self.assertTrue(result.is_empty)

    def test_malformed_line_reported_as_parse_error_not_raised(self):
        path = self._write("not a valid line\n")
        result = validate_label_file(path, CLASS_NAMES)
        self.assertFalse(result.is_clean)
        self.assertEqual(len(result.parse_errors), 1)

    def test_out_of_range_class_id(self):
        path = self._write("99 0.5 0.5 0.2 0.3\n")
        result = validate_label_file(path, CLASS_NAMES)
        self.assertIn(99, result.out_of_range_class_ids)
        self.assertFalse(result.is_clean)

    def test_negative_class_id_out_of_range(self):
        path = self._write("-1 0.5 0.5 0.2 0.3\n")
        result = validate_label_file(path, CLASS_NAMES)
        self.assertIn(-1, result.out_of_range_class_ids)

    def test_zero_width_is_degenerate(self):
        path = self._write("0 0.5 0.5 0.0 0.3\n")
        result = validate_label_file(path, CLASS_NAMES)
        self.assertEqual(result.degenerate_box_lines, [1])
        self.assertFalse(result.is_clean)

    def test_negative_height_is_degenerate(self):
        path = self._write("0 0.5 0.5 0.2 -0.1\n")
        result = validate_label_file(path, CLASS_NAMES)
        self.assertEqual(result.degenerate_box_lines, [1])

    def test_box_extending_past_right_edge_is_out_of_bounds(self):
        path = self._write("0 0.95 0.5 0.2 0.1\n")  # x_max = 1.05
        result = validate_label_file(path, CLASS_NAMES)
        self.assertEqual(result.out_of_bounds_box_lines, [1])
        self.assertFalse(result.is_clean)

    def test_box_extending_past_left_edge_is_out_of_bounds(self):
        path = self._write("0 0.05 0.5 0.2 0.1\n")  # x_min = -0.05
        result = validate_label_file(path, CLASS_NAMES)
        self.assertEqual(result.out_of_bounds_box_lines, [1])

    def test_box_exactly_at_edge_is_within_tolerance(self):
        path = self._write("0 0.1 0.5 0.2 0.1\n")  # x_min = 0.0 exactly
        result = validate_label_file(path, CLASS_NAMES)
        self.assertEqual(result.out_of_bounds_box_lines, [])

    def test_duplicate_box_line_detected(self):
        path = self._write("0 0.5 0.5 0.2 0.3\n0 0.5 0.5 0.2 0.3\n")
        result = validate_label_file(path, CLASS_NAMES)
        self.assertEqual(result.duplicate_box_lines, [2])
        self.assertFalse(result.is_clean)

    def test_similar_but_distinct_boxes_not_flagged_duplicate(self):
        path = self._write("0 0.5 0.5 0.2 0.3\n0 0.51 0.5 0.2 0.3\n")
        result = validate_label_file(path, CLASS_NAMES)
        self.assertEqual(result.duplicate_box_lines, [])

    def test_unreadable_file_reports_parse_error_not_raised(self):
        missing = self.root / "does_not_exist.txt"
        result = validate_label_file(missing, CLASS_NAMES)
        self.assertFalse(result.is_clean)
        self.assertEqual(len(result.parse_errors), 1)

    def test_to_dict_shape(self):
        path = self._write("0 0.5 0.5 0.2 0.3\n")
        result = validate_label_file(path, CLASS_NAMES)
        d = result.to_dict()
        self.assertEqual(d["box_count"], 1)
        self.assertTrue(d["is_clean"])


class TestValidateAnnotations(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.root = Path(self.tmpdir.name)

    def _write(self, relative_path: str, text: str):
        full = self.root / relative_path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(text, encoding="utf-8")

    def test_aggregates_across_multiple_images(self):
        self._write("s1/a.jpg", "")  # image content irrelevant here
        self._write("s1/a.txt", "0 0.5 0.5 0.2 0.3\n")
        self._write("s1/b.jpg", "")
        self._write("s1/b.txt", "1 0.2 0.2 0.1 0.1\n2 0.6 0.6 0.1 0.1\n")

        manifest = new_manifest(
            [
                DatasetImage(image_path="s1/a.jpg", session_id="s1", label_path="s1/a.txt"),
                DatasetImage(image_path="s1/b.jpg", session_id="s1", label_path="s1/b.txt"),
            ]
        )
        result = validate_annotations(manifest, CLASS_NAMES, self.root)

        self.assertEqual(len(result.file_results), 2)
        self.assertEqual(result.total_boxes, 3)
        self.assertTrue(result.is_clean)
        self.assertEqual(result.per_class_box_counts, {0: 1, 1: 1, 2: 1})

    def test_images_without_label_path_are_skipped_not_errored(self):
        self._write("s1/a.jpg", "")
        manifest = new_manifest([DatasetImage(image_path="s1/a.jpg", session_id="s1", label_path=None)])
        result = validate_annotations(manifest, CLASS_NAMES, self.root)
        self.assertEqual(result.file_results, [])

    def test_missing_label_file_is_skipped_not_double_reported(self):
        self._write("s1/a.jpg", "")
        manifest = new_manifest(
            [DatasetImage(image_path="s1/a.jpg", session_id="s1", label_path="s1/missing.txt")]
        )
        result = validate_annotations(manifest, CLASS_NAMES, self.root)
        self.assertEqual(result.file_results, [])

    def test_empty_label_file_counted_as_empty_not_error(self):
        self._write("s1/a.jpg", "")
        self._write("s1/a.txt", "")
        manifest = new_manifest([DatasetImage(image_path="s1/a.jpg", session_id="s1", label_path="s1/a.txt")])
        result = validate_annotations(manifest, CLASS_NAMES, self.root)
        self.assertEqual(result.empty_label_file_count, 1)
        self.assertTrue(result.is_clean)

    def test_dirty_file_marks_overall_result_dirty(self):
        self._write("s1/a.jpg", "")
        self._write("s1/a.txt", "99 0.5 0.5 0.2 0.3\n")
        manifest = new_manifest([DatasetImage(image_path="s1/a.jpg", session_id="s1", label_path="s1/a.txt")])
        result = validate_annotations(manifest, CLASS_NAMES, self.root)
        self.assertFalse(result.is_clean)

    def test_to_dict_shape(self):
        manifest = new_manifest([])
        result = validate_annotations(manifest, CLASS_NAMES, self.root)
        d = result.to_dict()
        self.assertEqual(d["total_boxes"], 0)
        self.assertTrue(d["is_clean"])


if __name__ == "__main__":
    unittest.main()
