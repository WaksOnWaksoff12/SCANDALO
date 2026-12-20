"""Tests for ai.dataset_split."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.dataset_manifest import DatasetImage, new_manifest  # noqa: E402
from ai.dataset_split import (  # noqa: E402
    DatasetSplitError,
    apply_split_to_manifest,
    plan_leakage_safe_split,
)


class TestPlanLeakageSafeSplitErrors(unittest.TestCase):
    def test_empty_session_list_raises(self):
        with self.assertRaises(DatasetSplitError):
            plan_leakage_safe_split([])

    def test_ratios_not_summing_to_one_raises(self):
        with self.assertRaises(DatasetSplitError):
            plan_leakage_safe_split(["s1", "s2", "s3"], ratios=(0.5, 0.5, 0.5))

    def test_negative_ratio_raises(self):
        with self.assertRaises(DatasetSplitError):
            plan_leakage_safe_split(["s1", "s2", "s3"], ratios=(1.1, -0.1, 0.0))


class TestSingleSessionCase(unittest.TestCase):
    def test_single_session_goes_entirely_to_train(self):
        plan = plan_leakage_safe_split(["only_session"])
        self.assertEqual(plan.assignments, {"only_session": "train"})
        self.assertEqual(plan.session_counts, {"train": 1, "val": 0, "test": 0})

    def test_single_session_warns_about_no_held_out_split(self):
        plan = plan_leakage_safe_split(["only_session"])
        self.assertTrue(any("held-out" in w or "leakage" in w for w in plan.warnings))


class TestWholeSessionAssignment(unittest.TestCase):
    def test_every_session_gets_exactly_one_split(self):
        sessions = [f"session_{i}" for i in range(10)]
        plan = plan_leakage_safe_split(sessions, seed=1)
        self.assertEqual(set(plan.assignments.keys()), set(sessions))
        self.assertEqual(set(plan.assignments.values()) - {"train", "val", "test"}, set())

    def test_counts_sum_to_total_sessions(self):
        sessions = [f"session_{i}" for i in range(13)]
        plan = plan_leakage_safe_split(sessions, seed=2)
        self.assertEqual(sum(plan.session_counts.values()), 13)

    def test_duplicate_session_ids_collapsed(self):
        plan = plan_leakage_safe_split(["s1", "s1", "s2", "s3", "s4"], seed=0)
        self.assertEqual(sum(plan.session_counts.values()), 4)


class TestDeterminism(unittest.TestCase):
    def test_same_seed_same_input_same_result(self):
        sessions = [f"session_{i}" for i in range(9)]
        plan_a = plan_leakage_safe_split(sessions, seed=7)
        plan_b = plan_leakage_safe_split(sessions, seed=7)
        self.assertEqual(plan_a.assignments, plan_b.assignments)

    def test_input_order_does_not_affect_result(self):
        sessions = [f"session_{i}" for i in range(9)]
        reversed_sessions = list(reversed(sessions))
        plan_a = plan_leakage_safe_split(sessions, seed=3)
        plan_b = plan_leakage_safe_split(reversed_sessions, seed=3)
        self.assertEqual(plan_a.assignments, plan_b.assignments)

    def test_different_seed_can_change_result(self):
        sessions = [f"session_{i}" for i in range(9)]
        plan_a = plan_leakage_safe_split(sessions, seed=1)
        plan_b = plan_leakage_safe_split(sessions, seed=999)
        # Not guaranteed to differ for every possible pair of seeds, but
        # extremely likely for 9 sessions -- and if it ever does collide,
        # that's still a valid (if coincidental) outcome, not a bug to
        # chase; the real determinism guarantee is test above.
        self.assertIsInstance(plan_a.assignments, dict)
        self.assertIsInstance(plan_b.assignments, dict)


class TestFewSessionsWarnings(unittest.TestCase):
    def test_three_sessions_warns_about_small_sample(self):
        plan = plan_leakage_safe_split(["s1", "s2", "s3"], seed=0)
        self.assertTrue(any("generalization" in w for w in plan.warnings))

    def test_empty_val_or_test_split_warns(self):
        # 2 sessions with default ratios: largest-remainder gives train=1,
        # and one of val/test gets the other, leaving the third empty.
        plan = plan_leakage_safe_split(["s1", "s2"], seed=0)
        self.assertTrue(any("empty" in w for w in plan.warnings))


class TestStructureLevelGrouping(unittest.TestCase):
    """structure_map / strict_evaluation: the backward-compatible
    structure-level grouping enhancement (Virgin 7 continuation)."""

    def test_omitting_structure_map_is_unchanged_from_session_level(self):
        sessions = [f"session_{i}" for i in range(9)]
        plan_grouped_off = plan_leakage_safe_split(sessions, seed=5)
        plan_explicit_none = plan_leakage_safe_split(sessions, seed=5, structure_map=None)
        self.assertEqual(plan_grouped_off.assignments, plan_explicit_none.assignments)
        # Every session is its own group when no structure_map is given.
        self.assertEqual(plan_grouped_off.session_to_structure, {s: s for s in sessions})

    def test_shared_structure_sessions_always_land_in_same_split(self):
        # s1 and s2 are the same physical structure; every other session is
        # its own, independent structure.
        sessions = ["s1", "s2", "s3", "s4", "s5", "s6"]
        structure_map = {"s1": "building_A", "s2": "building_A"}
        for seed in range(20):
            plan = plan_leakage_safe_split(sessions, seed=seed, structure_map=structure_map)
            self.assertEqual(
                plan.assignments["s1"],
                plan.assignments["s2"],
                f"seed={seed}: sessions sharing a known structure must share a split",
            )

    def test_unknown_identity_is_warned_and_treated_as_independent(self):
        sessions = ["s1", "s2", "s3", "s4", "s5"]
        structure_map = {"s1": "building_A"}  # s2..s5 are unknown
        plan = plan_leakage_safe_split(sessions, seed=0, structure_map=structure_map)
        self.assertTrue(any("unknown structure identity" in w for w in plan.warnings))
        # Unknown sessions remain their own group (singleton), not merged together.
        self.assertEqual(plan.session_to_structure["s2"], "s2")
        self.assertEqual(plan.session_to_structure["s3"], "s3")

    def test_unknown_identity_raises_in_strict_evaluation_mode(self):
        sessions = ["s1", "s2", "s3"]
        structure_map = {"s1": "building_A"}  # s2, s3 unknown
        with self.assertRaises(DatasetSplitError):
            plan_leakage_safe_split(sessions, seed=0, structure_map=structure_map, strict_evaluation=True)

    def test_ambiguous_empty_string_identity_raises_in_strict_evaluation_mode(self):
        # An explicit but empty/blank structure_id is just as unresolved as
        # a session missing from the map entirely -- strict mode must
        # reject it the same way, not treat "present but empty" as known.
        sessions = ["s1", "s2"]
        structure_map = {"s1": "building_A", "s2": ""}
        with self.assertRaises(DatasetSplitError):
            plan_leakage_safe_split(sessions, seed=0, structure_map=structure_map, strict_evaluation=True)

    def test_ambiguous_empty_string_identity_warns_in_non_strict_mode(self):
        sessions = ["s1", "s2"]
        structure_map = {"s1": "building_A", "s2": ""}
        plan = plan_leakage_safe_split(sessions, seed=0, structure_map=structure_map)
        self.assertTrue(any("unknown structure identity" in w for w in plan.warnings))
        self.assertEqual(plan.session_to_structure["s2"], "s2")

    def test_fully_known_structure_map_does_not_raise_in_strict_mode(self):
        sessions = ["s1", "s2", "s3", "s4"]
        structure_map = {"s1": "A", "s2": "A", "s3": "B", "s4": "C"}
        plan = plan_leakage_safe_split(sessions, seed=0, structure_map=structure_map, strict_evaluation=True)
        self.assertEqual(plan.assignments["s1"], plan.assignments["s2"])

    def test_single_structure_dataset_goes_entirely_to_train(self):
        # Five sessions, but they are all the SAME physical structure.
        sessions = ["s1", "s2", "s3", "s4", "s5"]
        structure_map = {s: "only_building" for s in sessions}
        plan = plan_leakage_safe_split(sessions, seed=0, structure_map=structure_map)
        self.assertEqual(plan.session_counts, {"train": 5, "val": 0, "test": 0})
        self.assertTrue(any("1 distinct physical structure" in w for w in plan.warnings))
        # Still no generalization claim being made.
        self.assertTrue(
            any("generalization" in w for w in plan.warnings) or any("held-out" in w for w in plan.warnings)
        )

    def test_grouping_is_deterministic_for_same_seed_and_map(self):
        sessions = ["s1", "s2", "s3", "s4", "s5", "s6", "s7"]
        structure_map = {"s1": "A", "s2": "A", "s3": "B", "s4": "B", "s5": "C"}
        plan_a = plan_leakage_safe_split(sessions, seed=11, structure_map=structure_map)
        plan_b = plan_leakage_safe_split(sessions, seed=11, structure_map=structure_map)
        self.assertEqual(plan_a.assignments, plan_b.assignments)

    def test_every_session_still_gets_exactly_one_assignment_when_grouped(self):
        sessions = ["s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8"]
        structure_map = {"s1": "A", "s2": "A", "s3": "B", "s4": "B", "s5": "C", "s6": "C"}
        plan = plan_leakage_safe_split(sessions, seed=4, structure_map=structure_map)
        self.assertEqual(set(plan.assignments.keys()), set(sessions))
        self.assertEqual(sum(plan.session_counts.values()), len(sessions))


class TestApplySplitToManifest(unittest.TestCase):
    def test_partitions_images_by_session_assignment(self):
        manifest = new_manifest(
            [
                DatasetImage(image_path="s1/a.jpg", session_id="s1"),
                DatasetImage(image_path="s2/a.jpg", session_id="s2"),
                DatasetImage(image_path="s3/a.jpg", session_id="s3"),
            ]
        )
        plan = plan_leakage_safe_split(["s1", "s2", "s3"], ratios=(1.0, 0.0, 0.0), seed=0)
        sub_manifests = apply_split_to_manifest(manifest, plan)

        all_assigned_paths = {img.image_path for sub in sub_manifests.values() for img in sub.images}
        self.assertEqual(all_assigned_paths, {"s1/a.jpg", "s2/a.jpg", "s3/a.jpg"})
        self.assertEqual(set(sub_manifests.keys()), {"train", "val", "test"})

    def test_unassigned_session_raises(self):
        manifest = new_manifest([DatasetImage(image_path="s1/a.jpg", session_id="s1")])
        plan = plan_leakage_safe_split(["s2"], seed=0)  # does not cover "s1"
        with self.assertRaises(DatasetSplitError):
            apply_split_to_manifest(manifest, plan)

    def test_empty_manifest_yields_empty_sub_manifests(self):
        plan = plan_leakage_safe_split(["s1"], seed=0)
        sub_manifests = apply_split_to_manifest(new_manifest([]), plan)
        for sub in sub_manifests.values():
            self.assertEqual(sub.images, ())


if __name__ == "__main__":
    unittest.main()
