"""Flask route wiring a point-to-point measurement request to the
existing Virgin 4 measurement engine.

Virgin 5, Stage 5D. This module computes NOTHING itself -- every number
in the response comes from `measurements/` (measurement_point.py,
distance_measurement.py, measurement_quality.py, measurement_report.py),
the exact same modules `cli_measure.py` already uses, called the exact
same way. This route only: resolves a scan name through the same
allowlist Stage 5A built, loads it, parses two point indices out of the
request body, and serializes whatever `MeasurementReport.to_dict()`
returns -- unchanged.

Scope boundary, stated explicitly (not a silent omission): plane-snapping
(`measurements/plane_snapping.py`) is NOT exposed through this endpoint.
The website's Stage 5C picker only ever produces a point-cloud index (an
OBSERVED_POINT), never a snap request, so there is nothing in the current
UI that would call it; `cli_measure.py` is unaffected and still supports
--snap-*-plane-* exactly as before. Adding it here would need its own
allowlist/validation design for plane report + plane-cloud file access
(parallel to scan_registry.py, since plane artifacts live in a
scans/processed/ subdirectory Stage 5A deliberately keeps unreachable by
scan name) -- left for a future stage if the project owner wants
in-browser plane snapping, not implemented speculatively now.
"""

from __future__ import annotations

from flask import Blueprint, abort, jsonify, request

from geometry.scan_loader import GeometryType, ScanLoadError, load_scan
from measurements.distance_measurement import DistanceMeasurementError, measure_point_to_point
from measurements.measurement_point import MeasurementPointError, point_from_cloud_index
from measurements.measurement_quality import MeasurementQualityError, build_measurement_quality_report
from measurements.measurement_report import MeasurementReportError, new_measurement_report
from web.scan_registry import ScanRegistryError, resolve_scan_path, validate_scan_name

measurements_bp = Blueprint("measurements", __name__, url_prefix="/api")


class _RequestValidationError(ValueError):
    """Raised for a malformed measurement request body."""


def _parse_point_index(payload, key: str) -> int:
    if key not in payload:
        raise _RequestValidationError(f"Missing '{key}' in request body.")
    value = payload[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise _RequestValidationError(
            f"'{key}' must be a JSON integer point index, got {value!r}."
        )
    return value


@measurements_bp.post("/scans/<name>/measure")
def measure_scan(name: str):
    try:
        validate_scan_name(name)
        scan_path = resolve_scan_path(name)
    except ScanRegistryError:
        abort(404, description=f"Scan '{name}' was not found.")

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        abort(400, description="Request body must be a JSON object.")

    try:
        index_a = _parse_point_index(payload, "point_a_index")
        index_b = _parse_point_index(payload, "point_b_index")
    except _RequestValidationError as exc:
        abort(400, description=str(exc))

    try:
        loaded = load_scan(str(scan_path))
    except ScanLoadError as exc:
        abort(500, description=f"Could not load scan '{name}': {exc}")

    if loaded.geometry_type is not GeometryType.POINT_CLOUD:
        abort(400, description=f"Scan '{name}' is not a point cloud.")

    cloud = loaded.geometry

    try:
        point_a = point_from_cloud_index(cloud, index_a, name)
        point_b = point_from_cloud_index(cloud, index_b, name)
    except MeasurementPointError as exc:
        abort(400, description=str(exc))

    try:
        measurement = measure_point_to_point(point_a, point_b)
    except DistanceMeasurementError as exc:
        abort(400, description=str(exc))

    try:
        quality = build_measurement_quality_report(measurement)
    except MeasurementQualityError as exc:
        abort(500, description=str(exc))

    try:
        report = new_measurement_report(name, measurement, quality)
    except MeasurementReportError as exc:
        abort(500, description=str(exc))

    return jsonify(report.to_dict())
