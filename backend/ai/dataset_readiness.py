"""Compose existing validation results into one explicit dataset
readiness verdict.

Virgin 7 completion (GTX no-db sprint). This module never re-checks
anything ai.dataset_manifest, ai.annotation_validation, or
ai.dataset_split already check -- it only *reads* their results and adds
the one cross-check none of them can do alone: whether every session
referenced by a manifest actually has a corresponding SessionMetadata
record, i.e. whether anyone has ever recorded looking at that session's
source data at all.

This makes no claim about dataset *quality* (class balance, image count
sufficiency, annotation correctness, or real-world generalization) --
only about specific, checkable preconditions: clean manifest/annotation
structure, every session's source-data completeness having actually
been recorded as inspected (never assumed), and a split plan that is not
silently proceeding with unknown structure identity.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from ai.annotation_validation import AnnotationValidationResult
from ai.dataset_manifest import ManifestValidationResult
from ai.dataset_split import SplitPlan
from ai.session_tracking import SessionMetadata

# A manifest/annotation problem exists; nothing past this dataset should
# be trusted until it is fixed.
NOT_READY = "not_ready"

# Structure and annotations are clean, but at least one image has no
# recorded label_path yet -- the next real step is annotation, not
# splitting or training.
READY_FOR_ANNOTATION = "ready_for_annotation"

# Every image is structurally sound and has a recorded label_path.
# This says nothing about whether those labels are *correct*.
READY_FOR_SPLITTING = "ready_for_splitting"

VALID_STATUSES = (NOT_READY, READY_FOR_ANNOTATION, READY_FOR_SPLITTING)


@dataclass
class DatasetReadiness:
    status: str
    blocking_reasons: List[str] = field(default_factory=list)
    advisory_notes: List[str] = field(default_factory=list)
    sessions_missing_metadata: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "blocking_reasons": list(self.blocking_reasons),
            "advisory_notes": list(self.advisory_notes),
            "sessions_missing_metadata": list(self.sessions_missing_metadata),
        }


def assess_dataset_readiness(
    manifest_result: ManifestValidationResult,
    annotation_result: AnnotationValidationResult,
    session_metadata: Optional[Dict[str, SessionMetadata]] = None,
    split_plan: Optional[SplitPlan] = None,
) -> DatasetReadiness:
    """Combine results already computed elsewhere into one readiness
    verdict. Never raises -- an incomplete or dirty dataset is a status
    to report, not an error to throw.

    `session_metadata`, if supplied, maps session_id -> SessionMetadata
    for whatever sessions have been inspected so far (e.g. loaded from
    `datasets/sessions/<id>/session_meta.json` files). A session present
    in the manifest but absent from this map is flagged as an advisory
    note (not a blocking reason -- a dataset can be structurally ready
    for annotation/splitting while source-data completeness for some
    session is still unrecorded; that is a data-acquisition gap, not a
    manifest defect).
    """
    blocking_reasons: List[str] = []
    advisory_notes: List[str] = []
    sessions_missing_metadata: List[str] = []

    if not manifest_result.is_clean:
        blocking_reasons.append(
            "Manifest validation found missing files, duplicate image paths, or duplicate "
            "image content -- see manifest_validation in the dataset report."
        )
    if not annotation_result.is_clean:
        blocking_reasons.append(
            "Annotation validation found malformed, out-of-range, or duplicate boxes -- see "
            "annotation_validation in the dataset report."
        )
    if manifest_result.image_count == 0:
        blocking_reasons.append("Manifest has zero images.")

    if session_metadata is not None:
        sessions_missing_metadata = sorted(set(manifest_result.session_ids) - set(session_metadata.keys()))
        if sessions_missing_metadata:
            advisory_notes.append(
                f"{len(sessions_missing_metadata)} session(s) in the manifest have no "
                f"SessionMetadata record at all: {sessions_missing_metadata}. Source-data "
                "completeness (raw .db, RGB frames, depth maps, camera intrinsics, camera "
                "poses) for these sessions has never been recorded as inspected."
            )
    else:
        advisory_notes.append(
            "No session_metadata was supplied to this assessment; source-data completeness "
            "for every session in this manifest is therefore unknown, not confirmed absent."
        )

    if split_plan is not None:
        advisory_notes.extend(split_plan.warnings)

    if blocking_reasons:
        status = NOT_READY
    elif manifest_result.images_without_label_path:
        status = READY_FOR_ANNOTATION
    else:
        status = READY_FOR_SPLITTING

    return DatasetReadiness(
        status=status,
        blocking_reasons=blocking_reasons,
        advisory_notes=advisory_notes,
        sessions_missing_metadata=sessions_missing_metadata,
    )
