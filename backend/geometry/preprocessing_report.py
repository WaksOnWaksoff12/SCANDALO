"""Build and write a JSON quality report describing a preprocessing run.

Virgin 2, Stage 2D. A preprocessing run is a sequence of stages (mesh
sampling, voxel downsampling, statistical outlier removal, ...) applied
to a scan. This module records, per stage: the operation name, its
parameters, point/vertex counts before and after, bounding boxes before
and after, whatever attribute notes the stage wants to attach (e.g.
"colors_carried_over": false), and that stage's own warnings -- then
writes the whole report as grouped JSON.

`record_stage()` is deliberately generic: it takes the geometry objects
(a TriangleMesh and/or PointCloud) directly, not a Stage 2A/2B/2C
Result dataclass, so this module has no import dependency on those and
stays testable/usable on its own. A caller (e.g. the Stage 2E CLI) reads
counts/bounds/attribute_notes/warnings off whichever Result object it has
and passes them through.

This module does not import from, or modify, report.py (Virgin 1) or any
other existing file -- its own write-safety checks (overwrite protection,
refusing to target the original scan file) are a self-contained
reimplementation of the same conventions, kept deliberately consistent
with report.py's behavior.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import open3d as o3d

BoundsTuple = Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]]

COORDINATE_UNITS_UNVERIFIED_NOTE = (
    "Coordinate units are unverified. Do not assume meters or centimeters "
    "for any point count, bounding box, or voxel_size value in this report."
)

PREPROCESSING_NOT_MEASUREMENT_GRADE_NOTE = (
    "Sampling, downsampling, and outlier removal are approximations that "
    "can alter or discard small geometric details (thin edges, sparse far "
    "corners, fine surface texture). A processed point cloud is not "
    "automatically measurement-grade geometry -- it is a preprocessing "
    "intermediate for further geometric work, not a validated replacement "
    "for the original scan."
)


class PreprocessingReportError(Exception):
    """Raised when a preprocessing report cannot be safely built or written."""


@dataclass
class StageRecord:
    operation: str
    parameters: Dict[str, Any] = field(default_factory=dict)

    point_count_before: Optional[int] = None
    point_count_after: Optional[int] = None
    bounding_box_before: Optional[BoundsTuple] = None
    bounding_box_after: Optional[BoundsTuple] = None

    attribute_notes: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "operation": self.operation,
            "parameters": dict(self.parameters),
            "point_count_before": self.point_count_before,
            "point_count_after": self.point_count_after,
            "bounding_box_before": _bbox_to_dict(self.bounding_box_before),
            "bounding_box_after": _bbox_to_dict(self.bounding_box_after),
            "attribute_notes": dict(self.attribute_notes),
            "warnings": list(self.warnings),
        }


@dataclass
class PreprocessingReport:
    source_path: str
    coordinate_units: str = "unverified"
    stages: List[StageRecord] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def add_stage(self, record: StageRecord) -> None:
        self.stages.append(record)

    def to_dict(self) -> dict:
        total_removed = sum(
            (s.point_count_before - s.point_count_after)
            for s in self.stages
            if s.point_count_before is not None and s.point_count_after is not None
        )
        final_point_count = self.stages[-1].point_count_after if self.stages else None
        return {
            "metadata": {
                "source_path": self.source_path,
                "coordinate_units": self.coordinate_units,
            },
            "stages": [s.to_dict() for s in self.stages],
            "summary": {
                "stage_count": len(self.stages),
                "final_point_count": final_point_count,
                "total_points_removed_across_stages": total_removed,
            },
            "notes": list(self.notes),
        }


def new_preprocessing_report(source_path: Union[str, Path], coordinate_units: str = "unverified") -> PreprocessingReport:
    """Create a PreprocessingReport pre-populated with the project's
    standard cautionary notes (unverified units; not measurement-grade),
    the same way scan_inspector's results always carry their disclaimers."""
    return PreprocessingReport(
        source_path=str(source_path),
        coordinate_units=coordinate_units,
        notes=[COORDINATE_UNITS_UNVERIFIED_NOTE, PREPROCESSING_NOT_MEASUREMENT_GRADE_NOTE],
    )


def record_stage(
    operation: str,
    parameters: Optional[Dict[str, Any]] = None,
    geometry_before=None,
    geometry_after=None,
    attribute_notes: Optional[Dict[str, Any]] = None,
    warnings: Optional[List[str]] = None,
) -> StageRecord:
    """Build a StageRecord from the geometry objects directly.

    `geometry_before`/`geometry_after` may each be an
    open3d.geometry.TriangleMesh, an open3d.geometry.PointCloud, or None
    (when not applicable to a given stage). Raises PreprocessingReportError
    for any other type.
    """
    return StageRecord(
        operation=operation,
        parameters=dict(parameters) if parameters else {},
        point_count_before=_element_count(geometry_before),
        point_count_after=_element_count(geometry_after),
        bounding_box_before=_bounds(geometry_before),
        bounding_box_after=_bounds(geometry_after),
        attribute_notes=dict(attribute_notes) if attribute_notes else {},
        warnings=list(warnings) if warnings else [],
    )


def write_preprocessing_report(
    report: PreprocessingReport,
    destination: Union[str, Path],
    source_scan_path: Union[str, Path],
    overwrite: bool = False,
) -> Path:
    """Write `report` as a JSON file to `destination`.

    Mirrors report.py's safety conventions: creates the destination's
    parent directory if needed; raises PreprocessingReportError if the
    destination resolves to the original scan file, if it exists as a
    directory, or if it already exists as a file and `overwrite` is
    False.
    """
    destination = Path(destination)
    source_scan_path = Path(source_scan_path)

    resolved_dest = destination.resolve()
    try:
        resolved_source = source_scan_path.resolve()
    except OSError:
        resolved_source = source_scan_path

    if resolved_dest == resolved_source:
        raise PreprocessingReportError(
            f"Refusing to write the report over the original scan file: {destination}"
        )

    if destination.exists() and destination.is_dir():
        raise PreprocessingReportError(f"Destination is a directory, not a file: {destination}")

    if destination.exists() and not overwrite:
        raise PreprocessingReportError(
            f"Report already exists at {destination}. Pass overwrite=True to replace it."
        )

    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise PreprocessingReportError(
            f"Could not create report directory {destination.parent}: {exc}"
        ) from exc

    try:
        with open(destination, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2)
    except OSError as exc:
        raise PreprocessingReportError(f"Could not write report to {destination}: {exc}") from exc

    return destination


def _element_count(geometry) -> Optional[int]:
    if geometry is None:
        return None
    if isinstance(geometry, o3d.geometry.TriangleMesh):
        return len(geometry.vertices)
    if isinstance(geometry, o3d.geometry.PointCloud):
        return len(geometry.points)
    raise PreprocessingReportError(
        f"Unsupported geometry type for reporting: {type(geometry).__name__}"
    )


def _bounds(geometry) -> Optional[BoundsTuple]:
    if geometry is None:
        return None
    if _element_count(geometry) == 0:
        return None
    min_bound = tuple(float(v) for v in geometry.get_min_bound())
    max_bound = tuple(float(v) for v in geometry.get_max_bound())
    extent = tuple(mx - mn for mn, mx in zip(min_bound, max_bound))
    return min_bound, max_bound, extent


def _bbox_to_dict(bbox: Optional[BoundsTuple]) -> Optional[dict]:
    if bbox is None:
        return None
    min_bound, max_bound, extent = bbox
    return {"min": list(min_bound), "max": list(max_bound), "extent": list(extent)}
