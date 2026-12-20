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

Session-level splitting alone has a known gap: it cannot prevent leakage
when *multiple sessions scan the same physical structure*, since nothing
above stops two correlated sessions of one building from landing in
different splits. `structure_map` (optional, see
`plan_leakage_safe_split`) closes that gap by splitting at the structure
level instead, when structure identity is actually known -- it never
invents or assumes an identity that was not explicitly recorded.
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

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
    session_to_structure: Dict[str, str] = field(default_factory=dict)  # session_id -> group key actually used

    def to_dict(self) -> dict:
        return {
            "assignments": dict(sorted(self.assignments.items())),
            "session_counts": dict(self.session_counts),
            "seed": self.seed,
            "ratios": list(self.ratios),
            "warnings": list(self.warnings),
            "session_to_structure": dict(sorted(self.session_to_structure.items())),
        }


def plan_leakage_safe_split(
    session_ids: Sequence[str],
    ratios: Tuple[float, float, float] = (0.7, 0.15, 0.15),
    seed: int = 0,
    structure_map: Optional[Dict[str, str]] = None,
    strict_evaluation: bool = False,
) -> SplitPlan:
    """Assign each distinct session id in `session_ids` to exactly one of
    train/val/test, as a whole -- never split within a session.

    Deterministic: the same set of session ids (duplicates collapsed,
    input order irrelevant) and the same `ratios`/`seed` always produce
    the same assignment. Raises DatasetSplitError for an empty session
    list, or ratios that are negative or don't sum to ~1.0.

    `structure_map` (optional): session_id -> structure_id, identifying
    which sessions scanned the *same physical structure*. When given,
    splitting is performed at the structure level: every session sharing
    a structure_id is always assigned to the same split, as a group --
    closing the leakage gap plain session-level splitting cannot close
    (multiple sessions of one building landing in different splits).
    Omitting `structure_map` (the default) reproduces the original
    session-level-only behavior exactly; nothing changes for existing
    callers.

    A session absent from `structure_map`, or mapped to an empty/falsy
    value, has *unknown* structure identity. By default
    (`strict_evaluation=False`) it is treated as its own independent
    structure and a warning is recorded -- this is NOT a verified claim
    that it is actually a different physical building from any other
    session, only an acknowledgment that nothing is recorded either way.
    Pass `strict_evaluation=True` to instead raise DatasetSplitError when
    any session has unknown structure identity, for use once an
    evaluation claim actually depends on confirmed leakage-safety.

    Never silently assumes structure identity: a session is only ever
    grouped with another because `structure_map` explicitly says so.
    """
    if abs(sum(ratios) - 1.0) > 1e-6:
        raise DatasetSplitError(f"Split ratios must sum to 1.0, got {ratios} (sum={sum(ratios)}).")
    if any(r < 0 for r in ratios):
        raise DatasetSplitError(f"Split ratios must be non-negative, got {ratios}.")

    unique_sessions = sorted(set(session_ids))
    if not unique_sessions:
        raise DatasetSplitError("Cannot plan a split with zero sessions.")

    plan = SplitPlan(seed=seed, ratios=tuple(ratios))

    group_of: Dict[str, str] = {}
    if structure_map is None:
        for session_id in unique_sessions:
            group_of[session_id] = session_id
    else:
        unknown_sessions = []
        for session_id in unique_sessions:
            structure_id = structure_map.get(session_id) or None
            if structure_id is None:
                unknown_sessions.append(session_id)
                group_of[session_id] = session_id
            else:
                group_of[session_id] = structure_id
        if unknown_sessions:
            if strict_evaluation:
                raise DatasetSplitError(
                    "strict_evaluation=True requires a known structure identity for every "
                    f"session; unknown for: {sorted(unknown_sessions)}."
                )
            plan.warnings.append(
                f"{len(unknown_sessions)} session(s) have unknown structure identity and "
                f"were treated as their own independent structure: {sorted(unknown_sessions)}. "
                "This is not a verified claim they are different physical buildings from any "
                "other session -- only that nothing is recorded either way. Pass "
                "strict_evaluation=True to require known identities instead of proceeding "
                "with this assumption."
            )

    plan.session_to_structure = dict(group_of)

    group_members: Dict[str, List[str]] = defaultdict(list)
    for session_id, group_key in group_of.items():
        group_members[group_key].append(session_id)
    distinct_groups = sorted(group_members)
    n_groups = len(distinct_groups)
    n_sessions = len(unique_sessions)
    grouped = structure_map is not None

    group_sizes = Counter(group_of.values())
    multi_session_groups = {g: c for g, c in group_sizes.items() if c > 1}
    if multi_session_groups:
        plan.warnings.append(
            f"{sum(multi_session_groups.values())} session(s) were grouped into "
            f"{len(multi_session_groups)} known physical structure(s) with more than one "
            "session each; splitting was performed at the structure level so these "
            "sessions always land in the same split."
        )

    if n_groups < 2:
        for session_id in unique_sessions:
            plan.assignments[session_id] = "train"
        plan.session_counts = {"train": n_sessions, "val": 0, "test": 0}
        if grouped and n_groups != n_sessions:
            plan.warnings.append(
                f"Only 1 distinct physical structure available (covering {n_sessions} "
                "session(s)). All data was assigned to 'train'; 'val' and 'test' are empty. "
                "A held-out evaluation split is not possible without leakage until at least "
                "2-3 independently-scanned structures exist."
            )
        else:
            plan.warnings.append(
                f"Only {n_sessions} distinct session(s) available. All data was assigned to "
                "'train'; 'val' and 'test' are empty. A held-out evaluation split is not "
                "possible without leakage until at least 2-3 independently-scanned sessions "
                "exist."
            )
        return plan

    shuffled = list(distinct_groups)
    random.Random(seed).shuffle(shuffled)

    split_sizes = _largest_remainder_allocation(n_groups, ratios)
    group_counts = dict(zip(SPLIT_NAMES, split_sizes))

    if group_counts["val"] == 0 or group_counts["test"] == 0:
        unit = "distinct physical structures" if grouped else "distinct sessions"
        plan.warnings.append(
            f"With only {n_groups} {unit}, the requested ratios {ratios} round to "
            f"{group_counts}. One or more splits is empty; evaluation on an empty split is "
            "not meaningful."
        )

    session_counts = {name: 0 for name in SPLIT_NAMES}
    index = 0
    for split_name in SPLIT_NAMES:
        for _ in range(group_counts[split_name]):
            group_key = shuffled[index]
            index += 1
            for session_id in group_members[group_key]:
                plan.assignments[session_id] = split_name
                session_counts[split_name] += 1

    plan.session_counts = session_counts
    if n_groups < 5:
        unit = "distinct physical structures" if grouped else "distinct sessions"
        plan.warnings.append(
            f"Only {n_groups} {unit} total. Even a non-empty split with this few "
            "independently-leakage-safe units should not be read as evidence of real "
            "generalization -- per CLAUDE.md section 8 and the project owner's standing "
            "instruction, no claim of generalization from a single building (or a small "
            "handful of structures) is made or implied by this split."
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
