"""Tests for ai.dataset_readiness."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.annotation_validation import AnnotationValidationResult  # noqa: E402
from ai.dataset_manifest import ManifestValidationResult  # noqa: E402
from ai.dataset_readiness import (  # noqa: E402
    NOT_READY,
    READY_FOR_ANNOTATION,
    READY_FOR_SPLITTING,
    VALID_STATUSES,
    assess_dataset_readiness,
)
from ai.dataset_split import plan_leakage_safe_split  # noqa: E402
from ai.session_tracking import SessionMetadata  # noqa: E402


def _clean_manifest_result(session_ids, images_without_label_path=None):
    return ManifestValidationResult(
        session_ids=sorted(session_ids),
        image_count=max(len(session_ids), 1),
        images_without_label_path=list(images_without_label_path or []),
    )


def _clean_annotation_result():
    return AnnotationValidationResult()


class TestAssessDatasetReadiness(unittest.TestCase):
    def test_dirty_manifest_is_not_ready(self):
        manifest_result = _clean_manifest_result(["s1"])
        manifest_result.missing_image_files = ["s1/a.jpg"]
        readiness = assess_dataset_readiness(manifest_result, _clean_annotation_result())
        self.assertEqual(readiness.status, NOT_READY)
        self.assertTrue(readiness.blocking_reasons)

    def test_dirty_annotations_is_not_ready(self):
        manifest_result = _clean_manifest_result(["s1"])
        annotation_result = AnnotationValidationResult()
        from ai.annotation_validation import LabelFileResult

        annotation_result.file_results = [LabelFileResult(label_path="s1/a.txt", parse_errors=["bad line"])]
        readiness = assess_dataset_readiness(manifest_result, annotation_result)
        self.assertEqual(readiness.status, NOT_READY)

    def test_zero_images_is_not_ready(self):
        manifest_result = ManifestValidationResult(session_ids=[], image_count=0)
        readiness = assess_dataset_readiness(manifest_result, _clean_annotation_result())
        self.assertEqual(readiness.status, NOT_READY)
        self.assertTrue(any("zero images" in r for r in readiness.blocking_reasons))

    def test_clean_but_unlabeled_images_is_ready_for_annotation(self):
        manifest_result = _clean_manifest_result(["s1"], images_without_label_path=["s1/a.jpg"])
        readiness = assess_dataset_readiness(manifest_result, _clean_annotation_result())
        self.assertEqual(readiness.status, READY_FOR_ANNOTATION)

    def test_clean_and_fully_labeled_is_ready_for_splitting(self):
        manifest_result = _clean_manifest_result(["s1"], images_without_label_path=[])
        readiness = assess_dataset_readiness(manifest_result, _clean_annotation_result())
        self.assertEqual(readiness.status, READY_FOR_SPLITTING)

    def test_missing_session_metadata_is_advisory_not_blocking(self):
        manifest_result = _clean_manifest_result(["s1", "s2"])
        session_metadata = {"s1": SessionMetadata(session_id="s1", source_description="d")}
        readiness = assess_dataset_readiness(
            manifest_result, _clean_annotation_result(), session_metadata=session_metadata
        )
        self.assertEqual(readiness.sessions_missing_metadata, ["s2"])
        self.assertTrue(any("s2" in note for note in readiness.advisory_notes))
        # A missing metadata record is advisory, not blocking -- it does not
        # by itself prevent a clean manifest from being ready.
        self.assertEqual(readiness.blocking_reasons, [])

    def test_no_session_metadata_supplied_notes_unknown_not_absent(self):
        manifest_result = _clean_manifest_result(["s1"])
        readiness = assess_dataset_readiness(manifest_result, _clean_annotation_result())
        self.assertTrue(any("unknown, not confirmed absent" in note for note in readiness.advisory_notes))

    def test_split_plan_warnings_are_folded_into_advisory_notes(self):
        manifest_result = _clean_manifest_result(["s1"])
        split_plan = plan_leakage_safe_split(["s1"])  # single session -> warns about no held-out split
        readiness = assess_dataset_readiness(manifest_result, _clean_annotation_result(), split_plan=split_plan)
        self.assertTrue(any("held-out" in note or "leakage" in note for note in readiness.advisory_notes))

    def test_single_structure_never_implies_independent_evaluation(self):
        # Two sessions, but both the SAME physical structure: readiness must
        # never report this as capable of supporting an independent
        # train/val/test evaluation -- the split plan's own warning says so
        # explicitly, and it must survive into the readiness notes, not be
        # dropped. The status itself only ever describes structural
        # preparation (ready_for_annotation/ready_for_splitting/not_ready),
        # never an evaluation or generalization claim.
        manifest_result = _clean_manifest_result(["s1", "s2"], images_without_label_path=[])
        structure_map = {"s1": "only_building", "s2": "only_building"}
        split_plan = plan_leakage_safe_split(["s1", "s2"], structure_map=structure_map)
        readiness = assess_dataset_readiness(manifest_result, _clean_annotation_result(), split_plan=split_plan)
        self.assertTrue(any("1 distinct physical structure" in note for note in readiness.advisory_notes))
        self.assertTrue(
            any("not possible without leakage" in note for note in readiness.advisory_notes)
        )
        self.assertIn(readiness.status, VALID_STATUSES)
        self.assertNotIn("evaluation", readiness.status)
        self.assertNotIn("generaliz", readiness.status)

    def test_status_never_contains_accuracy_or_generalization_language(self):
        # The fixed, small set of status strings itself must never be able
        # to spell out an accuracy or generalization claim, regardless of
        # input -- checked directly against the module's own constants
        # rather than one assembled readiness object, since this is a
        # property of the vocabulary, not of any one scenario.
        for status in VALID_STATUSES:
            for banned in ("accura", "generaliz", "valid_model", "performance"):
                self.assertNotIn(banned, status)

    def test_to_dict_shape(self):
        manifest_result = _clean_manifest_result(["s1"])
        readiness = assess_dataset_readiness(manifest_result, _clean_annotation_result())
        d = readiness.to_dict()
        self.assertEqual(
            set(d.keys()),
            {"status", "blocking_reasons", "advisory_notes", "sessions_missing_metadata"},
        )


if __name__ == "__main__":
    unittest.main()
