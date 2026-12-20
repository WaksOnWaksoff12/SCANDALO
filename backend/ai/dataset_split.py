"""Leakage-safe, deterministic session-level dataset splitting.

Virgin 7, Stage B. RTAB-Map frames from one scanning session are highly
auto-correlated (adjacent video-rate views of the same surfaces), so a
train/val/test split must assign whole *sessions* to a single split --
never shuffle and split at the individual-image level, which would leak
near-duplicate frames across splits and produce a meaninglessly
optimistic validation score.

Splitting is by session *count*, not image count, using a seeded
pseudo-random shuffle plus the largest-remainder method for
deterministic, reproducible ratio rounding. With very few sessions --
the expected state for a while, per the project owner's explicit
decision that dataset-infrastructure work may begin before all planned
scans exist -- a safe three-way split is often not possible at all;
this is reported as an explicit warning, never silently worked around
by falling back to image-level shuffling.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

from ai.dataset_manifest import DatasetManifest

SPLIT_NAMES = ("train", "val", "test")


class DatasetSplitError(Exception):
    """Raised when a split plan cannot be safely computed."""


@dataclass
class SplitPlan:
    assignments: Dict[str, str] = field(default_factory=dict)  # session_id -> "train"/"val"/"test"
    session_counts: Dict[str, int] = field(default_factory=dict)  # split name -> number of sessions
    seed: int = 0
    ratios: Tuple[float, float, float] = (0.7, 0.15, 0.15)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "assignments": dict(sorted(self.assignments.items())),
            "session_counts": dict(self.session_counts),
            "seed": self.seed,
            "ratios": list(self.ratios),
            "warnings": list(self.warnings),
        }


def plan_leakage_safe_split(
    session_ids: Sequence[str],
    ratios: Tuple[float, float, float] = (0.7, 0.15, 0.15),
    seed: int = 0,
) -> SplitPlan:
    """Assign each distinct session id in `session_ids` to exactly one of
    train/val/test, as a whole -- never split within a session.

    Deterministic: the same set of session ids (duplicates collapsed,
    input order irrelevant) and the same `ratios`/`seed` always produce
    the same assignment. Raises DatasetSplitError for an empty session
    list, or ratios that are negative or don't sum to ~1.0.
    """
    if abs(sum(ratios) - 1.0) > 1e-6:
        raise DatasetSplitError(f"Split ratios must sum to 1.0, got {ratios} (sum={sum(ratios)}).")
    if any(r < 0 for r in ratios):
        raise DatasetSplitError(f"Split ratios must be non-negative, got {ratios}.")

    unique_sessions = sorted(set(session_ids))
    if not unique_sessions:
        raise DatasetSplitError("Cannot plan a split with zero sessions.")

    plan = SplitPlan(seed=seed, ratios=tuple(ratios))
    n = len(unique_sessions)

    if n < 2:
        for session_id in unique_sessions:
            plan.assignments[session_id] = "train"
        plan.session_counts = {"train": n, "val": 0, "test": 0}
        plan.warnings.append(
            f"Only {n} distinct session(s) available. All data was assigned to 'train'; "
            "'val' and 'test' are empty. A held-out evaluation split is not possible without "
            "leakage until at least 2-3 independently-scanned sessions exist."
        )
        return plan

    shuffled = list(unique_sessions)
    random.Random(seed).shuffle(shuffled)

    split_sizes = _largest_remainder_allocation(n, ratios)
    counts = dict(zip(SPLIT_NAMES, split_sizes))

    if counts["val"] == 0 or counts["test"] == 0:
        plan.warnings.append(
            f"With only {n} distinct sessions, the requested ratios {ratios} round to "
            f"{counts}. One or more splits is empty; evaluation on an empty split is "
            "not meaningful."
        )

    index = 0
    for split_name in SPLIT_NAMES:
        for _ in range(counts[split_name]):
            plan.assignments[shuffled[index]] = split_name
            index += 1

    plan.session_counts = counts
    if n < 5:
        plan.warnings.append(
            f"Only {n} distinct sessions total. Even a non-empty split with this few "
            "sessions should not be read as evidence of real generalization -- per "
            "CLAUDE.md section 8 and the project owner's standing instruction, no claim "
            "of generalization from a single building (or a small handful of sessions) "
            "is made or implied by this split."
        )
    return plan


def apply_split_to_manifest(manifest: DatasetManifest, split_plan: SplitPlan) -> Dict[str, DatasetManifest]:
    """Partition `manifest` into up to three sub-manifests, one per split
    name, using `split_plan.assignments`.

    Raises DatasetSplitError if any image's session_id has no assignment
    in the plan -- an unassigned session is a planning bug, not
    something to silently drop images for.
    """
    buckets: Dict[str, List] = {name: [] for name in SPLIT_NAMES}
    for img in manifest.images:
        split_name = split_plan.assignments.get(img.session_id)
        if split_name is None:
            raise DatasetSplitError(
                f"Image {img.image_path!r} belongs to session {img.session_id!r}, which has "
                "no split assignment in this plan."
            )
        buckets[split_name].append(img)

    return {name: DatasetManifest(images=tuple(images), notes=manifest.notes) for name, images in buckets.items()}


def _largest_remainder_allocation(total: int, ratios: Tuple[float, float, float]) -> List[int]:
    """Allocate `total` whole items across len(ratios) buckets proportional
    to `ratios`, using the largest-remainder method so the allocation sums
    to exactly `total` and is deterministic for given inputs."""
    raw = [r * total for r in ratios]
    base = [int(x) for x in raw]
    remainder = total - sum(base)
    order = sorted(range(len(ratios)), key=lambda i: (raw[i] - base[i]), reverse=True)
    for i in range(remainder):
        base[order[i]] += 1
    return base
