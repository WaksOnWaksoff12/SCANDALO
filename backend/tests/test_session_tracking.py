"""Tests for ai.session_tracking."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.dataset_manifest import DatasetImage, new_manifest  # noqa: E402
from ai.session_tracking import (  # noqa: E402
    SessionMetadata,
    SessionMetadataError,
    build_structure_map,
    load_session_metadata,
    summarize_sessions,
    write_session_metadata,
)


class TestSummarizeSessions(unittest.TestCase):
    def test_empty_manifest_yields_no_sessions(self):
        self.assertEqual(summarize_sessions(new_manifest([])), ())

    def test_groups_and_counts_by_session(self):
        manifest = new_manifest(
            [
                DatasetImage(image_path="s1/a.jpg", session_id="s1", label_path="s1/a.txt"),
                DatasetImage(image_path="s1/b.jpg", session_id="s1"),
                DatasetImage(image_path="s2/a.jpg", session_id="s2", label_path="s2/a.txt"),
            ]
        )
        summaries = {s.session_id: s for s in summarize_sessions(manifest)}

        self.assertEqual(summaries["s1"].image_count, 2)
        self.assertEqual(summaries["s1"].images_with_label_path, 1)
        self.assertEqual(summaries["s1"].images_without_label_path, 1)
        self.assertEqual(summaries["s2"].image_count, 1)
        self.assertEqual(summaries["s2"].images_with_label_path, 1)

    def test_sessions_returned_sorted_by_id_regardless_of_input_order(self):
        manifest = new_manifest(
            [
                DatasetImage(image_path="z/a.jpg", session_id="z_session"),
                DatasetImage(image_path="a/a.jpg", session_id="a_session"),
            ]
        )
        session_ids = [s.session_id for s in summarize_sessions(manifest)]
        self.assertEqual(session_ids, ["a_session", "z_session"])

    def test_summary_to_dict_shape(self):
        manifest = new_manifest([DatasetImage(image_path="s1/a.jpg", session_id="s1")])
        d = summarize_sessions(manifest)[0].to_dict()
        self.assertEqual(
            set(d.keys()), {"session_id", "image_count", "images_with_label_path", "images_without_label_path"}
        )


class TestSessionMetadataRoundTrip(unittest.TestCase):
    def test_to_dict_from_dict_round_trip(self):
        meta = SessionMetadata(
            session_id="s1",
            source_description="JOHN RICK BARRACKS, iPhone 17 Pro Max LiDAR scan",
            acquisition_date="2026-01-15",
            has_raw_db=True,
            has_rgb_frames=None,
            has_depth_maps=False,
            has_camera_intrinsics=None,
            has_camera_poses=None,
            notes="example",
        )
        self.assertEqual(SessionMetadata.from_dict(meta.to_dict()), meta)

    def test_to_dict_from_dict_round_trip_with_known_structure_id(self):
        # The round-trip test above only ever exercises structure_id=None
        # (the default); a known, non-None structure_id must also survive
        # a full to_dict -> JSON-shaped dict -> from_dict round trip, since
        # that is exactly the path session_meta.json files take on disk.
        meta = SessionMetadata(
            session_id="s1",
            source_description="JOHN RICK BARRACKS, iPhone 17 Pro Max LiDAR scan",
            structure_id="building_A",
        )
        round_tripped = SessionMetadata.from_dict(meta.to_dict())
        self.assertEqual(round_tripped, meta)
        self.assertEqual(round_tripped.structure_id, "building_A")

    def test_defaults_are_not_yet_inspected(self):
        meta = SessionMetadata(session_id="s1", source_description="desc")
        self.assertIsNone(meta.has_raw_db)
        self.assertIsNone(meta.has_rgb_frames)
        self.assertIsNone(meta.has_depth_maps)
        self.assertIsNone(meta.has_camera_intrinsics)
        self.assertIsNone(meta.has_camera_poses)
        self.assertIsNone(meta.structure_id)

    def test_from_dict_missing_required_field_raises(self):
        with self.assertRaises(SessionMetadataError):
            SessionMetadata.from_dict({"session_id": "s1"})


class TestBuildStructureMap(unittest.TestCase):
    def test_known_structure_ids_are_mapped(self):
        records = [
            SessionMetadata(session_id="s1", source_description="d", structure_id="building_A"),
            SessionMetadata(session_id="s2", source_description="d", structure_id="building_A"),
            SessionMetadata(session_id="s3", source_description="d", structure_id="building_B"),
        ]
        self.assertEqual(
            build_structure_map(records),
            {"s1": "building_A", "s2": "building_A", "s3": "building_B"},
        )

    def test_unknown_structure_id_is_omitted_not_defaulted(self):
        records = [
            SessionMetadata(session_id="s1", source_description="d", structure_id="building_A"),
            SessionMetadata(session_id="s2", source_description="d"),  # structure_id=None
        ]
        structure_map = build_structure_map(records)
        self.assertIn("s1", structure_map)
        self.assertNotIn("s2", structure_map)

    def test_conflicting_structure_id_for_same_session_raises(self):
        records = [
            SessionMetadata(session_id="s1", source_description="d", structure_id="building_A"),
            SessionMetadata(session_id="s1", source_description="d", structure_id="building_B"),
        ]
        with self.assertRaises(SessionMetadataError):
            build_structure_map(records)

    def test_repeated_identical_structure_id_is_not_a_conflict(self):
        records = [
            SessionMetadata(session_id="s1", source_description="d", structure_id="building_A"),
            SessionMetadata(session_id="s1", source_description="d", structure_id="building_A"),
        ]
        self.assertEqual(build_structure_map(records), {"s1": "building_A"})

    def test_empty_input_yields_empty_map(self):
        self.assertEqual(build_structure_map([]), {})


class TestSessionMetadataFileIO(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.root = Path(self.tmpdir.name)

    def test_write_then_load_round_trip(self):
        meta = SessionMetadata(session_id="s1", source_description="desc", has_raw_db=False)
        dest = self.root / "session_meta.json"
        write_session_metadata(meta, dest)
        loaded = load_session_metadata(dest)
        self.assertEqual(loaded, meta)

    def test_load_missing_file_raises(self):
        with self.assertRaises(SessionMetadataError):
            load_session_metadata(self.root / "missing.json")

    def test_write_refuses_overwrite_without_flag(self):
        meta = SessionMetadata(session_id="s1", source_description="desc")
        dest = self.root / "session_meta.json"
        write_session_metadata(meta, dest)
        with self.assertRaises(SessionMetadataError):
            write_session_metadata(meta, dest)

    def test_write_overwrite_true_succeeds(self):
        dest = self.root / "session_meta.json"
        write_session_metadata(SessionMetadata(session_id="s1", source_description="d1"), dest)
        write_session_metadata(
            SessionMetadata(session_id="s1", source_description="d2"), dest, overwrite=True
        )
        self.assertEqual(load_session_metadata(dest).source_description, "d2")

    def test_write_creates_parent_directories(self):
        dest = self.root / "nested" / "session_meta.json"
        write_session_metadata(SessionMetadata(session_id="s1", source_description="d"), dest)
        self.assertTrue(dest.exists())


if __name__ == "__main__":
    unittest.main()
