"""Tests for ai.dataset_manifest."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.dataset_manifest import (  # noqa: E402
    DatasetImage,
    DatasetManifest,
    DatasetManifestError,
    is_inside_raw_sessions_dir,
    load_manifest,
    new_manifest,
    validate_manifest,
    write_manifest,
)


class TestDatasetImage(unittest.TestCase):
    def test_to_dict_round_trip(self):
        img = DatasetImage(image_path="a/b.jpg", session_id="s1", label_path="a/b.txt", notes="x")
        self.assertEqual(DatasetImage.from_dict(img.to_dict()), img)

    def test_from_dict_missing_required_field_raises(self):
        with self.assertRaises(DatasetManifestError):
            DatasetImage.from_dict({"session_id": "s1"})

    def test_from_dict_normalizes_backslashes(self):
        img = DatasetImage.from_dict({"image_path": "a\\b.jpg", "session_id": "s1", "label_path": "a\\b.txt"})
        self.assertEqual(img.image_path, "a/b.jpg")
        self.assertEqual(img.label_path, "a/b.txt")

    def test_from_dict_empty_label_path_becomes_none(self):
        img = DatasetImage.from_dict({"image_path": "a.jpg", "session_id": "s1", "label_path": ""})
        self.assertIsNone(img.label_path)

    def test_label_path_none_by_default(self):
        img = DatasetImage(image_path="a.jpg", session_id="s1")
        self.assertIsNone(img.label_path)


class TestDatasetManifestRoundTrip(unittest.TestCase):
    def test_new_manifest_and_to_dict_from_dict(self):
        images = [
            DatasetImage(image_path="a.jpg", session_id="s1", label_path="a.txt"),
            DatasetImage(image_path="b.jpg", session_id="s2"),
        ]
        manifest = new_manifest(images, notes="hello")
        round_tripped = DatasetManifest.from_dict(manifest.to_dict())
        self.assertEqual(round_tripped, manifest)

    def test_empty_manifest(self):
        manifest = new_manifest([])
        self.assertEqual(manifest.images, ())


class TestLoadWriteManifest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.root = Path(self.tmpdir.name)

    def test_write_then_load_round_trip(self):
        manifest = new_manifest([DatasetImage(image_path="a.jpg", session_id="s1")], notes="n")
        dest = self.root / "manifest.json"
        write_manifest(manifest, dest)
        loaded = load_manifest(dest)
        self.assertEqual(loaded, manifest)

    def test_load_missing_file_raises(self):
        with self.assertRaises(DatasetManifestError):
            load_manifest(self.root / "does_not_exist.json")

    def test_load_malformed_json_raises(self):
        bad = self.root / "bad.json"
        bad.write_text("{not valid json", encoding="utf-8")
        with self.assertRaises(DatasetManifestError):
            load_manifest(bad)

    def test_write_refuses_overwrite_without_flag(self):
        manifest = new_manifest([])
        dest = self.root / "manifest.json"
        write_manifest(manifest, dest)
        with self.assertRaises(DatasetManifestError):
            write_manifest(manifest, dest)

    def test_write_overwrite_true_succeeds(self):
        dest = self.root / "manifest.json"
        write_manifest(new_manifest([]), dest)
        write_manifest(new_manifest([DatasetImage(image_path="x.jpg", session_id="s1")]), dest, overwrite=True)
        loaded = load_manifest(dest)
        self.assertEqual(len(loaded.images), 1)

    def test_write_refuses_directory_destination(self):
        with self.assertRaises(DatasetManifestError):
            write_manifest(new_manifest([]), self.root)

    def test_write_refuses_raw_sessions_dir(self):
        dest = self.root / "datasets" / "sessions" / "s1" / "manifest.json"
        with self.assertRaises(DatasetManifestError):
            write_manifest(new_manifest([]), dest)

    def test_write_creates_parent_directories(self):
        dest = self.root / "nested" / "dir" / "manifest.json"
        write_manifest(new_manifest([]), dest)
        self.assertTrue(dest.exists())


class TestIsInsideRawSessionsDir(unittest.TestCase):
    def test_detects_datasets_sessions(self):
        self.assertTrue(is_inside_raw_sessions_dir(Path("project/datasets/sessions/s1/manifest.json")))

    def test_case_insensitive(self):
        self.assertTrue(is_inside_raw_sessions_dir(Path("project/Datasets/Sessions/s1/x.json")))

    def test_datasets_manifests_not_flagged(self):
        self.assertFalse(is_inside_raw_sessions_dir(Path("project/datasets/manifests/x.json")))

    def test_unrelated_path_not_flagged(self):
        self.assertFalse(is_inside_raw_sessions_dir(Path("project/output/x.json")))


class TestValidateManifest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.root = Path(self.tmpdir.name)

    def _write_file(self, relative_path: str, content: bytes = b"data"):
        full = self.root / relative_path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(content)
        return full

    def test_dataset_root_missing_raises(self):
        manifest = new_manifest([])
        with self.assertRaises(DatasetManifestError):
            validate_manifest(manifest, self.root / "does_not_exist")

    def test_clean_manifest_reports_no_problems(self):
        self._write_file("s1/a.jpg", b"image-a")
        self._write_file("s1/a.txt", b"0 0.5 0.5 0.2 0.2\n")
        manifest = new_manifest([DatasetImage(image_path="s1/a.jpg", session_id="s1", label_path="s1/a.txt")])

        result = validate_manifest(manifest, self.root)

        self.assertTrue(result.is_clean)
        self.assertEqual(result.image_count, 1)
        self.assertEqual(result.session_ids, ["s1"])
        self.assertEqual(result.missing_image_files, [])
        self.assertEqual(result.missing_label_files, [])

    def test_missing_image_file_is_reported(self):
        manifest = new_manifest([DatasetImage(image_path="s1/missing.jpg", session_id="s1")])
        result = validate_manifest(manifest, self.root)
        self.assertIn("s1/missing.jpg", result.missing_image_files)
        self.assertFalse(result.is_clean)

    def test_missing_label_file_is_reported(self):
        self._write_file("s1/a.jpg", b"image-a")
        manifest = new_manifest(
            [DatasetImage(image_path="s1/a.jpg", session_id="s1", label_path="s1/missing.txt")]
        )
        result = validate_manifest(manifest, self.root)
        self.assertIn("s1/missing.txt", result.missing_label_files)
        self.assertFalse(result.is_clean)

    def test_image_without_label_path_is_reported(self):
        self._write_file("s1/a.jpg", b"image-a")
        manifest = new_manifest([DatasetImage(image_path="s1/a.jpg", session_id="s1")])
        result = validate_manifest(manifest, self.root)
        self.assertEqual(result.images_without_label_path, ["s1/a.jpg"])
        # Not having a label yet is not itself a structural "dirty" flag.
        self.assertTrue(result.is_clean)

    def test_duplicate_image_path_entry_is_reported(self):
        self._write_file("s1/a.jpg", b"image-a")
        manifest = new_manifest(
            [
                DatasetImage(image_path="s1/a.jpg", session_id="s1"),
                DatasetImage(image_path="s1/a.jpg", session_id="s1"),
            ]
        )
        result = validate_manifest(manifest, self.root)
        self.assertEqual(result.duplicate_image_paths, ["s1/a.jpg"])
        self.assertFalse(result.is_clean)

    def test_duplicate_image_content_under_different_paths_is_reported(self):
        self._write_file("s1/a.jpg", b"identical-bytes")
        self._write_file("s2/b.jpg", b"identical-bytes")
        manifest = new_manifest(
            [
                DatasetImage(image_path="s1/a.jpg", session_id="s1"),
                DatasetImage(image_path="s2/b.jpg", session_id="s2"),
            ]
        )
        result = validate_manifest(manifest, self.root)
        self.assertEqual(len(result.duplicate_image_content), 1)
        self.assertEqual(result.duplicate_image_content[0]["image_paths"], ["s1/a.jpg", "s2/b.jpg"])
        self.assertFalse(result.is_clean)

    def test_distinct_image_content_not_flagged_as_duplicate(self):
        self._write_file("s1/a.jpg", b"bytes-one")
        self._write_file("s1/b.jpg", b"bytes-two")
        manifest = new_manifest(
            [
                DatasetImage(image_path="s1/a.jpg", session_id="s1"),
                DatasetImage(image_path="s1/b.jpg", session_id="s1"),
            ]
        )
        result = validate_manifest(manifest, self.root)
        self.assertEqual(result.duplicate_image_content, [])
        self.assertTrue(result.is_clean)

    def test_session_ids_sorted_and_deduplicated(self):
        self._write_file("s2/a.jpg")
        self._write_file("s1/b.jpg")
        manifest = new_manifest(
            [
                DatasetImage(image_path="s2/a.jpg", session_id="s2"),
                DatasetImage(image_path="s1/b.jpg", session_id="s1"),
            ]
        )
        result = validate_manifest(manifest, self.root)
        self.assertEqual(result.session_ids, ["s1", "s2"])

    def test_result_to_dict_shape(self):
        manifest = new_manifest([])
        result = validate_manifest(manifest, self.root)
        d = result.to_dict()
        self.assertEqual(
            set(d.keys()),
            {
                "missing_image_files",
                "missing_label_files",
                "duplicate_image_paths",
                "duplicate_image_content",
                "images_without_label_path",
                "session_ids",
                "image_count",
                "is_clean",
            },
        )


if __name__ == "__main__":
    unittest.main()
