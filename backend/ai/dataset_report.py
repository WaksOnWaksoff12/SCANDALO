"""Aggregate JSON report combining manifest validation, annotation
validation, session summaries, and a split plan into one document.

Virgin 7, Stage B/E. Mirrors the project's established report
convention (geometry.preprocessing_report, geometry.plane_detection_report,
measurements.measurement_report): a self-describing JSON file that
carries its own standing cautionary notes, so it means the same thing
read in isolation as it does read next to the command that produced it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Union

from ai.annotation_validation import AnnotationValidationResult
from ai.dataset_manifest import ManifestValidationResult, is_inside_raw_sessions_dir
from ai.dataset_readiness import DatasetReadiness
from ai.dataset_split import SplitPlan
from ai.session_tracking import SessionSummary

NO_FABRICATED_LABELS_NOTE = (
    "This report describes dataset structure and annotation syntax only. "
    "It never generates, infers, or fabricates a label -- every box and "
    "class id originates from whatever annotation file was already on "
    "disk when this report was built."
)

NO_3D_CORRESPONDENCE_NOTE = (
    "This report makes no claim that any 2D image, box, or class label "
    "corresponds to a specific 3D point, plane, or measurement from this "
    "project's geometry pipeline (backend/geometry, backend/measurements). "
    "2D-to-3D correspondence requires camera pose and intrinsics per "
    "session, tracked separately (ai.session_tracking.SessionMetadata), "
    "and is not established just because a dataset report exists."
)

NO_ACCURACY_CLAIM_NOTE = (
    "This report contains no model accuracy, mAP, or other evaluation "
    "metric of any kind -- no model has been trained. A clean validation "
    "result here means the dataset is structurally well-formed, not that "
    "a future model trained on it will generalize or perform well."
)


class DatasetReportError(Exception):
    """Raised when a dataset validation report cannot be safely written."""


@dataclass
class DatasetValidationReport:
    manifest_path: str
    dataset_root: str
    class_names: List[str]
    manifest_result: Optional[ManifestValidationResult] = None
    annotation_result: Optional[AnnotationValidationResult] = None
    session_summaries: List[SessionSummary] = field(default_factory=list)
    split_plan: Optional[SplitPlan] = None
    readiness: Optional[DatasetReadiness] = None
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "metadata": {
                "manifest_path": self.manifest_path,
                "dataset_root": self.dataset_root,
                "class_names": list(self.class_names),
            },
            "manifest_validation": self.manifest_result.to_dict() if self.manifest_result else None,
            "annotation_validation": self.annotation_result.to_dict() if self.annotation_result else None,
            "session_summaries": [s.to_dict() for s in self.session_summaries],
            "split_plan": self.split_plan.to_dict() if self.split_plan else None,
            "readiness": self.readiness.to_dict() if self.readiness else None,
            "notes": list(self.notes),
        }


def new_dataset_report(
    manifest_path: Union[str, Path],
    dataset_root: Union[str, Path],
    class_names: List[str],
) -> DatasetValidationReport:
    """Create a DatasetValidationReport pre-populated with the project's
    Virgin 7 standing cautionary notes, the same way every prior
    milestone's *_report() constructor pre-populates its own disclaimers."""
    return DatasetValidationReport(
        manifest_path=str(manifest_path),
        dataset_root=str(dataset_root),
        class_names=list(class_names),
        notes=[NO_FABRICATED_LABELS_NOTE, NO_3D_CORRESPONDENCE_NOTE, NO_ACCURACY_CLAIM_NOTE],
    )


def write_dataset_report(report: DatasetValidationReport, destination: Union[str, Path], overwrite: bool = False) -> Path:
    destination = Path(destination)

    if is_inside_raw_sessions_dir(destination):
        raise DatasetReportError(
            f"Refusing to write a dataset report into a raw sessions directory: {destination}."
        )
    if destination.exists() and destination.is_dir():
        raise DatasetReportError(f"Destination is a directory, not a file: {destination}")
    if destination.exists() and not overwrite:
        raise DatasetReportError(
            f"Dataset report already exists at {destination}. Pass overwrite=True to replace it."
        )

    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with open(destination, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2)
    except OSError as exc:
        raise DatasetReportError(f"Could not write dataset report to {destination}: {exc}") from exc

    return destination
