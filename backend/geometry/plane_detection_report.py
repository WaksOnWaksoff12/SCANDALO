"""Build and write a JSON quality report describing a plane-detection run.

Virgin 3, Stage 3D. Deliberately a SEPARATE report format from Virgin
2's ``preprocessing_report.py`` -- plane detection is not a sampling/
downsampling/outlier-removal pipeline, so it gets its own schema here
rather than reusing or modifying that module. (This also sidesteps the
known ``total_points_removed_across_stages`` sign bug documented in the
Virgin 2 handoff, which stays an open, separately-tracked issue in
``preprocessing_report.py`` and is not touched by this milestone.)

This module reuses ``point_cloud_writer.is_inside_original_scans_dir()``
(a small, generic, pure path-name check with no coupling to either
report's schema) rather than reimplementing that specific check a third
time; its own overwrite/original-scan-file safety checks are otherwise a
self-contained reimplementation of the same conventions used by
``report.py`` and ``preprocessing_report.py``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from geometry.multi_plane_detector import MultiPlaneDetectionResult
from geometry.plane_classifier import PlaneGeometryDescription
from geometry.point_cloud_writer import is_inside_original_scans_dir

COORDINATE_UNITS_UNVERIFIED_NOTE = (
    "Coordinate units are unverified. Do not assume meters or centimeters "
    "for any distance, extent, centroid, or residual value in this report."
)

PLANE_NOT_VERIFIED_COMPONENT_NOTE = (
    "A detected plane is a candidate geometric surface derived from RANSAC "
    "fitting of a point cloud -- it is not automatically one physical "
    "building component. Multiple disconnected physical surfaces can share "
    "the same fitted plane equation. A classification label "
    "(floor_candidate/ceiling_candidate/wall_candidate) is always a "
    "candidate, never a verified physical wall, floor, or ceiling."
)

RESIDUAL_WARNING_RATIO = 0.5
LOW_SUPPORT_FRACTION_THRESHOLD = 0.01


class PlaneDetectionReportError(Exception):
    """Raised when a plane-detection report cannot be safely built or written."""


@dataclass
class PlaneDetectionReport:
    source_path: str
    coordinate_units: str = "unverified"
    up_axis_label: Optional[str] = None
    scene_up_axis_range: Optional[Tuple[float, float]] = None
    parameters: Dict[str, Any] = field(default_factory=dict)
    plane_entries: List[Dict[str, Any]] = field(default_factory=list)
    original_point_count: int = 0
    unassigned_point_count: int = 0
    stopping_reason: str = ""
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        total_inlier_points = sum(entry["inlier_count"] for entry in self.plane_entries)
        return {
            "metadata": {
                "source_path": self.source_path,
                "coordinate_units": self.coordinate_units,
                "up_axis": self.up_axis_label,
                "scene_up_axis_range": (
                    list(self.scene_up_axis_range) if self.scene_up_axis_range is not None else None
                ),
            },
            "parameters": dict(self.parameters),
            "planes": list(self.plane_entries),
            "summary": {
                "plane_count": len(self.plane_entries),
                "original_point_count": self.original_point_count,
                "total_inlier_points": total_inlier_points,
                "unassigned_point_count": self.unassigned_point_count,
                "stopping_reason": self.stopping_reason,
            },
            "notes": list(self.notes),
        }


def _plane_entry_from_description(
    description: PlaneGeometryDescription, distance_threshold: Optional[float]
) -> Dict[str, Any]:
    warnings: List[str] = []
    if distance_threshold is not None and description.rms_residual > (
        RESIDUAL_WARNING_RATIO * distance_threshold
    ):
        warnings.append(
            f"RMS residual ({description.rms_residual:.6g}) exceeds "
            f"{RESIDUAL_WARNING_RATIO:.0%} of the distance_threshold used "
            f"({distance_threshold:.6g}) -- this may be a loose plane fit."
        )
    if description.inlier_fraction_of_original < LOW_SUPPORT_FRACTION_THRESHOLD:
        warnings.append(
            f"This plane accounts for only "
            f"{description.inlier_fraction_of_original:.2%} of the original "
            "cloud -- treat as a minor or possibly spurious surface."
        )

    return {
        "plane_index": description.plane_index,
        "normal": list(description.normal),
        "centroid": list(description.centroid),
        "extent": list(description.extent),
        "bounding_box_min": list(description.bounding_box_min),
        "bounding_box_max": list(description.bounding_box_max),
        "inlier_count": description.inlier_count,
        "inlier_fraction_of_original": description.inlier_fraction_of_original,
        "rms_residual": description.rms_residual,
        "max_abs_residual": description.max_abs_residual,
        "classification": description.classification,
        "classification_evidence": dict(description.classification_evidence),
        "warnings": warnings,
    }


def new_plane_detection_report(
    source_path: Union[str, Path],
    detection_result: MultiPlaneDetectionResult,
    descriptions: List[PlaneGeometryDescription],
    up_axis_label: Optional[str] = None,
    scene_up_axis_range: Optional[Tuple[float, float]] = None,
    coordinate_units: str = "unverified",
) -> PlaneDetectionReport:
    """Build a PlaneDetectionReport from a detection result and its
    per-plane descriptions (same order, one description per plane).

    Raises PlaneDetectionReportError if `descriptions` doesn't have
    exactly one entry per plane in `detection_result.planes`, in order.
    """
    if len(descriptions) != len(detection_result.planes):
        raise PlaneDetectionReportError(
            f"Expected {len(detection_result.planes)} plane descriptions "
            f"(one per detected plane), got {len(descriptions)}."
        )
    for plane, description in zip(detection_result.planes, descriptions):
        if description.plane_index != plane.plane_index:
            raise PlaneDetectionReportError(
                f"Description/plane order mismatch: plane {plane.plane_index} "
                f"paired with description for plane {description.plane_index}."
            )

    distance_threshold = detection_result.parameters.get("distance_threshold")

    notes = [COORDINATE_UNITS_UNVERIFIED_NOTE, PLANE_NOT_VERIFIED_COMPONENT_NOTE]
    if up_axis_label is None:
        notes.append(
            "No up_axis was supplied for this run; every plane's "
            "classification is 'unclassified (no orientation reference supplied)'."
        )

    report = PlaneDetectionReport(
        source_path=str(source_path),
        coordinate_units=coordinate_units,
        up_axis_label=up_axis_label,
        scene_up_axis_range=scene_up_axis_range,
        parameters=dict(detection_result.parameters),
        plane_entries=[
            _plane_entry_from_description(description, distance_threshold)
            for description in descriptions
        ],
        original_point_count=detection_result.original_point_count,
        unassigned_point_count=len(detection_result.unassigned_indices),
        stopping_reason=detection_result.stopping_reason,
        notes=notes,
    )
    return report


def write_plane_detection_report(
    report: PlaneDetectionReport,
    destination: Union[str, Path],
    source_scan_path: Union[str, Path],
    overwrite: bool = False,
) -> Path:
    """Write `report` as a JSON file to `destination`.

    Mirrors report.py's/preprocessing_report.py's safety conventions:
    creates the destination's parent directory if needed; raises
    PlaneDetectionReportError if the destination resolves to the
    original scan file, looks like it is inside a scans/original/
    directory, exists as a directory, or already exists as a file and
    `overwrite` is False.
    """
    destination = Path(destination)
    source_scan_path = Path(source_scan_path)

    resolved_dest = destination.resolve()
    try:
        resolved_source = source_scan_path.resolve()
    except OSError:
        resolved_source = source_scan_path

    if resolved_dest == resolved_source:
        raise PlaneDetectionReportError(
            f"Refusing to write the report over the original scan file: {destination}"
        )

    if is_inside_original_scans_dir(resolved_dest):
        raise PlaneDetectionReportError(
            f"Refusing to write a plane-detection report into an 'original' "
            f"scan directory: {destination}."
        )

    if destination.exists() and destination.is_dir():
        raise PlaneDetectionReportError(f"Destination is a directory, not a file: {destination}")

    if destination.exists() and not overwrite:
        raise PlaneDetectionReportError(
            f"Report already exists at {destination}. Pass overwrite=True to replace it."
        )

    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise PlaneDetectionReportError(
            f"Could not create report directory {destination.parent}: {exc}"
        ) from exc

    try:
        with open(destination, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2)
    except OSError as exc:
        raise PlaneDetectionReportError(f"Could not write report to {destination}: {exc}") from exc

    return destination
