"""Build, write, and freshness-check a JSON report describing a
dimension-candidate detection run.

Virgin 6, Stage 6B. Its own schema, deliberately separate from every
earlier report module in this project (``report.py``,
``preprocessing_report.py``, ``plane_detection_report.py``,
``measurement_report.py``) -- a dimension-candidate run is none of those
things. Reuses ``point_cloud_writer.is_inside_original_scans_dir()`` for
the same original-scan-directory safety check every earlier report
module uses, rather than reimplementing it again.

INTEGRITY AND STALENESS (approved Virgin 6 requirement C): a
dimension-candidate report is computed from a SPECIFIC plane-detection
report and a SPECIFIC set of saved ``plane_<NN>.ply`` inlier clouds.
RANSAC plane detection is stochastic (Virgin 3's own documented
limitation), so re-running it produces different plane clouds -- any
dimension-candidate report computed against the OLD ones is then stale.
This module records a SHA-256 hash of every artifact actually consumed
(the plane-detection report file itself, and each plane cloud file used)
at the moment the report was built, and provides
``find_staleness_mismatches()`` to recompute those same hashes later
and report exactly which file(s), if any, no longer match -- stdlib
``hashlib`` only, no new dependency.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Union

from geometry.dimension_candidates import (
    DimensionCandidate,
    DimensionCandidateDetectionResult,
    DimensionCandidateEndpoint,
    RejectedPlanePair,
)
from geometry.point_cloud_writer import is_inside_original_scans_dir

COORDINATE_UNITS_UNVERIFIED_NOTE = (
    "Coordinate units are unverified. Do not assume meters or centimeters "
    "for any separation, overlap, residual, or coordinate value in this report."
)

FITTED_PLANE_SEPARATION_NOTE = (
    "Every 'fitted_plane_separation' value here is a geometric distance "
    "between two independently RANSAC-fitted, PCA-verified planes -- it is "
    "NOT an observed point-to-point measurement (see the manual ruler's own "
    "measurement reports for that), and it is NOT a validated physical "
    "dimension. It must never be read as a wall width, room width, "
    "wall thickness, or floor-to-ceiling height merely because two planes "
    "happen to face each other."
)

ALGORITHMIC_ENDPOINT_NOTE = (
    "Every candidate's endpoint_a/endpoint_b is algorithmically constructed "
    "from the geometry of TWO planes at once (the center of their overlap "
    "region) -- it is never an observed scan point, a user-supplied "
    "coordinate, or a single-plane projection. See its own 'provenance' "
    "field, always 'algorithmically_constructed'."
)

PLANE_FIT_QUALITY_ONLY_NOTE = (
    "Each candidate's rms_residual_a/b and max_abs_residual_a/b describe "
    "how well that plane's own RANSAC inliers sit on its fitted equation -- "
    "a plane FIT quality indicator only. They are NOT a calibrated "
    "measurement-uncertainty bound for the reported separation and must "
    "never be read as one."
)

NO_AI_NOTE = (
    "This report is produced entirely by conventional geometry (RANSAC "
    "plane fitting, PCA, and NumPy bounding-box/overlap arithmetic). No "
    "AI model, prediction, or inference is involved anywhere in this "
    "milestone; nothing here is a fabricated or AI-generated measurement."
)

STALENESS_NOTE = (
    "This report's metadata.artifact_hashes records SHA-256 hashes of the "
    "exact plane-detection report and plane-cloud files consumed when it "
    "was generated. Because RANSAC plane detection is stochastic, a later "
    "re-run of plane detection can produce different plane_<NN>.ply files "
    "under the same names -- any candidate report computed against the "
    "earlier files is then stale. Use find_staleness_mismatches() (or the "
    "serving API's own freshness check) before treating this report's "
    "candidates as describing the CURRENT plane artifacts on disk."
)

REJECTED_PAIR_TRANSPARENCY_NOTE = (
    "Every rejected plane pair is kept, with its specific rejection "
    "reason(s) and whatever geometric evidence was computed before "
    "rejection -- never silently dropped."
)


class DimensionCandidateReportError(Exception):
    """Raised when a dimension-candidate report cannot be safely built,
    written, or freshness-checked."""


def compute_file_sha256(path: Union[str, Path]) -> str:
    """SHA-256 hex digest of the file at `path`, read in chunks (safe for
    a large plane cloud). Raises DimensionCandidateReportError if the
    file cannot be read."""
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise DimensionCandidateReportError(f"Could not read '{path}' to hash it: {exc}") from exc
    return digest.hexdigest()


def compute_consumed_artifact_hashes(
    plane_report_path: Union[str, Path], plane_cloud_paths: Dict[int, Union[str, Path]]
) -> Dict[str, Any]:
    """Hashes of the EXACT files actually consumed for one detection run:
    the plane-detection report itself, and each plane cloud file in
    `plane_cloud_paths` (keyed by plane_index). Deliberately takes the
    paths the caller actually opened (not an independent directory
    listing), so what is hashed can never drift from what was really
    read."""
    return {
        "plane_report_sha256": compute_file_sha256(plane_report_path),
        "plane_cloud_sha256": {
            str(index): compute_file_sha256(path)
            for index, path in sorted(plane_cloud_paths.items())
        },
    }


def find_staleness_mismatches(
    report_dict: Dict[str, Any],
    plane_report_path: Union[str, Path],
    planes_dir: Union[str, Path],
) -> List[str]:
    """Recomputes the hash of `plane_report_path` and of every
    plane_<NN>.ply file under `planes_dir` that `report_dict`'s own
    metadata.artifact_hashes.plane_cloud_sha256 recorded, and returns a
    human-readable description for each one that no longer matches (an
    empty list means every recorded artifact still matches on disk).
    Never raises for a mismatch itself -- that decision (reject, warn, or
    ignore) is left to the caller (see module docstring)."""
    try:
        recorded = report_dict["metadata"]["artifact_hashes"]
        recorded_report_hash = recorded["plane_report_sha256"]
        recorded_cloud_hashes = recorded["plane_cloud_sha256"]
    except (KeyError, TypeError) as exc:
        raise DimensionCandidateReportError(
            "report_dict is missing metadata.artifact_hashes; this does not "
            "look like a dimension-candidate report produced by this module."
        ) from exc

    mismatches: List[str] = []

    report_path = Path(plane_report_path)
    if not report_path.exists():
        mismatches.append(f"plane-detection report no longer exists: {report_path}")
    else:
        current_report_hash = compute_file_sha256(report_path)
        if current_report_hash != recorded_report_hash:
            mismatches.append(
                f"plane-detection report '{report_path}' has changed since this "
                "candidate report was generated (SHA-256 mismatch)."
            )

    planes_dir_path = Path(planes_dir)
    for index_str, recorded_hash in sorted(recorded_cloud_hashes.items()):
        plane_cloud_path = planes_dir_path / f"plane_{int(index_str):02d}.ply"
        if not plane_cloud_path.exists():
            mismatches.append(f"plane cloud file no longer exists: {plane_cloud_path}")
            continue
        current_hash = compute_file_sha256(plane_cloud_path)
        if current_hash != recorded_hash:
            mismatches.append(
                f"plane cloud '{plane_cloud_path}' has changed since this "
                "candidate report was generated (SHA-256 mismatch) -- plane "
                "detection was likely re-run."
            )

    return mismatches


@dataclass
class DimensionCandidateReport:
    source_scan_path: str
    plane_detection_report_path: str
    planes_dir: str
    artifact_hashes: Dict[str, Any]
    parameters: Dict[str, Any]
    candidates: List[DimensionCandidate]
    rejected_pairs: List[RejectedPlanePair]
    plane_count: int
    pair_count_considered: int
    generated_at: str
    coordinate_units: str = "unverified"
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "metadata": {
                "source_scan_path": self.source_scan_path,
                "plane_detection_report_path": self.plane_detection_report_path,
                "planes_dir": self.planes_dir,
                "coordinate_units": self.coordinate_units,
                "generated_at": self.generated_at,
                "artifact_hashes": self.artifact_hashes,
            },
            "parameters": dict(self.parameters),
            "candidates": [_candidate_to_dict(c) for c in self.candidates],
            "rejected_pairs": [_rejected_pair_to_dict(r) for r in self.rejected_pairs],
            "summary": {
                "plane_count": self.plane_count,
                "pair_count_considered": self.pair_count_considered,
                "candidate_count": len(self.candidates),
                "rejected_pair_count": len(self.rejected_pairs),
            },
            "notes": list(self.notes),
        }


def _endpoint_to_dict(endpoint: DimensionCandidateEndpoint) -> Dict[str, Any]:
    return {
        "coordinate": list(endpoint.coordinate),
        "plane_index": endpoint.plane_index,
        "provenance": endpoint.provenance,
        "nearest_observed_distance": endpoint.nearest_observed_distance,
        "details": dict(endpoint.details),
    }


def _candidate_to_dict(candidate: DimensionCandidate) -> Dict[str, Any]:
    return {
        "plane_index_a": candidate.plane_index_a,
        "plane_index_b": candidate.plane_index_b,
        "parallel_angle_deg": candidate.parallel_angle_deg,
        "fitted_plane_separation": candidate.separation,
        "overlap_fraction": candidate.overlap_fraction,
        "support_fraction_a": candidate.support_fraction_a,
        "support_fraction_b": candidate.support_fraction_b,
        "rms_residual_a": candidate.rms_residual_a,
        "rms_residual_b": candidate.rms_residual_b,
        "max_abs_residual_a": candidate.max_abs_residual_a,
        "max_abs_residual_b": candidate.max_abs_residual_b,
        "classification_a": candidate.classification_a,
        "classification_b": candidate.classification_b,
        "endpoint_a": _endpoint_to_dict(candidate.endpoint_a),
        "endpoint_b": _endpoint_to_dict(candidate.endpoint_b),
        "warnings": list(candidate.warnings),
    }


def _rejected_pair_to_dict(rejected: RejectedPlanePair) -> Dict[str, Any]:
    return {
        "plane_index_a": rejected.plane_index_a,
        "plane_index_b": rejected.plane_index_b,
        "reasons": list(rejected.reasons),
        "evidence": dict(rejected.evidence),
    }


def new_dimension_candidate_report(
    source_scan_path: Union[str, Path],
    plane_detection_report_path: Union[str, Path],
    planes_dir: Union[str, Path],
    detection_result: DimensionCandidateDetectionResult,
    artifact_hashes: Dict[str, Any],
    coordinate_units: str = "unverified",
) -> DimensionCandidateReport:
    """Build a DimensionCandidateReport from one detection run.

    Raises DimensionCandidateReportError if `detection_result` is not a
    DimensionCandidateDetectionResult, or `artifact_hashes` does not
    carry both expected keys (see compute_consumed_artifact_hashes()).
    """
    if not isinstance(detection_result, DimensionCandidateDetectionResult):
        raise DimensionCandidateReportError(
            f"Expected a DimensionCandidateDetectionResult, got {type(detection_result).__name__}."
        )
    if (
        not isinstance(artifact_hashes, dict)
        or "plane_report_sha256" not in artifact_hashes
        or "plane_cloud_sha256" not in artifact_hashes
    ):
        raise DimensionCandidateReportError(
            "artifact_hashes must contain 'plane_report_sha256' and "
            "'plane_cloud_sha256' (see compute_consumed_artifact_hashes())."
        )

    notes = [
        COORDINATE_UNITS_UNVERIFIED_NOTE,
        FITTED_PLANE_SEPARATION_NOTE,
        ALGORITHMIC_ENDPOINT_NOTE,
        PLANE_FIT_QUALITY_ONLY_NOTE,
        NO_AI_NOTE,
        STALENESS_NOTE,
        REJECTED_PAIR_TRANSPARENCY_NOTE,
    ]

    return DimensionCandidateReport(
        source_scan_path=str(source_scan_path),
        plane_detection_report_path=str(plane_detection_report_path),
        planes_dir=str(planes_dir),
        artifact_hashes=artifact_hashes,
        parameters=dict(detection_result.parameters),
        candidates=list(detection_result.candidates),
        rejected_pairs=list(detection_result.rejected_pairs),
        plane_count=detection_result.plane_count,
        pair_count_considered=detection_result.pair_count_considered,
        generated_at=datetime.now(timezone.utc).isoformat(),
        coordinate_units=coordinate_units,
        notes=notes,
    )


def write_dimension_candidate_report(
    report: DimensionCandidateReport,
    destination: Union[str, Path],
    source_scan_path: Union[str, Path],
    overwrite: bool = False,
) -> Path:
    """Write `report` as a JSON file to `destination`.

    Mirrors every earlier report module's safety conventions: creates
    the destination's parent directory if needed; raises
    DimensionCandidateReportError if the destination resolves to the
    original scan file, looks like it is inside a scans/original/
    directory, exists as a directory, or already exists as a file and
    `overwrite` is False.
    """
    if not isinstance(report, DimensionCandidateReport):
        raise DimensionCandidateReportError(
            f"Expected a DimensionCandidateReport, got {type(report).__name__}."
        )

    destination = Path(destination)
    source_scan_path = Path(source_scan_path)

    resolved_dest = destination.resolve()
    try:
        resolved_source = source_scan_path.resolve()
    except OSError:
        resolved_source = source_scan_path

    if resolved_dest == resolved_source:
        raise DimensionCandidateReportError(
            f"Refusing to write the report over the original scan file: {destination}"
        )

    if is_inside_original_scans_dir(resolved_dest):
        raise DimensionCandidateReportError(
            f"Refusing to write a dimension-candidate report into an 'original' "
            f"scan directory: {destination}."
        )

    if destination.exists() and destination.is_dir():
        raise DimensionCandidateReportError(f"Destination is a directory, not a file: {destination}")

    if destination.exists() and not overwrite:
        raise DimensionCandidateReportError(
            f"Report already exists at {destination}. Pass overwrite=True to replace it."
        )

    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise DimensionCandidateReportError(
            f"Could not create report directory {destination.parent}: {exc}"
        ) from exc

    try:
        with open(destination, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2)
    except OSError as exc:
        raise DimensionCandidateReportError(f"Could not write report to {destination}: {exc}") from exc

    return destination
