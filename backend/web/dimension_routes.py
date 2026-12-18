"""Flask route serving precomputed Virgin 6 dimension-candidate reports.

Virgin 6, Stage 6D. This route computes NOTHING -- every number was
already computed by ``cli_detect_dimensions.py`` (Stage 6C) and written
to ``scans/processed/<name>_dimension_candidates.json``. Serving it live
on every request would mean reloading and reprocessing plane clouds from
disk per request (no caching, by design -- see Virgin 5's handoff
section 11.5); precomputing once and serving the file, the same pattern
``scan_routes.py`` already uses for PLY files, keeps this endpoint fast.

STALENESS (approved Virgin 6 requirement C): before serving, this route
recomputes the SHA-256 hashes of the plane-detection report and plane
clouds the candidate report's own metadata says it was built from, and
REJECTS (HTTP 409) rather than serves a report whose recorded hashes no
longer match what is currently on disk -- a stale report is never
presented as describing the current plane artifacts.

SCOPE BOUNDARY (approved Virgin 6 requirement 8, same boundary Virgin
5's handoff section 11.3 already draws for manual plane-snapping): the
browser receives this report's candidates/evidence JSON only. No route
anywhere in this project serves a raw plane-cloud file; the
plane-detection report and plane-cloud paths this route reads (via
``plane_artifact_registry.resolve_contained_path``) are used purely
server-side, for the freshness check, and are never included in the
response body.
"""

from __future__ import annotations

import json

from flask import Blueprint, abort, jsonify

from geometry.dimension_candidate_report import (
    DimensionCandidateReportError,
    find_staleness_mismatches,
)
from web.plane_artifact_registry import (
    PlaneArtifactRegistryError,
    resolve_contained_path,
    resolve_dimension_candidates_path,
)
from web.scan_registry import ScanRegistryError, validate_scan_name

dimensions_bp = Blueprint("dimensions", __name__, url_prefix="/api")


@dimensions_bp.get("/scans/<name>/dimension-candidates")
def get_dimension_candidates(name: str):
    try:
        validate_scan_name(name)
    except ScanRegistryError as exc:
        abort(400, description=str(exc))

    try:
        report_path = resolve_dimension_candidates_path(name)
    except PlaneArtifactRegistryError:
        # Deliberately uniform 404 for "not generated yet" and "resolved
        # outside the allowed location" alike -- same convention
        # scan_routes.py already uses for scan lookups.
        abort(404, description=f"No dimension-candidate report is available for scan '{name}'.")

    try:
        with open(report_path, encoding="utf-8") as f:
            report_dict = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        abort(500, description=f"Could not read dimension-candidate report: {exc}")

    try:
        metadata = report_dict["metadata"]
        plane_report_path = resolve_contained_path(
            metadata["plane_detection_report_path"], "plane_detection_report_path"
        )
        planes_dir = resolve_contained_path(metadata["planes_dir"], "planes_dir")
    except (KeyError, TypeError) as exc:
        abort(500, description=f"Dimension-candidate report metadata is malformed: {exc}")
    except PlaneArtifactRegistryError as exc:
        abort(500, description=f"Dimension-candidate report metadata is invalid: {exc}")

    try:
        mismatches = find_staleness_mismatches(report_dict, plane_report_path, planes_dir)
    except DimensionCandidateReportError as exc:
        abort(500, description=str(exc))

    if mismatches:
        abort(
            409,
            description=(
                "This dimension-candidate report is stale relative to the "
                "current plane artifacts on disk and will not be served as "
                "current. Re-run cli_detect_dimensions.py to regenerate it. "
                "Mismatches: " + "; ".join(mismatches)
            ),
        )

    return jsonify(report_dict)
