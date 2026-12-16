"""Write scan inspection results to a structured JSON report file.

This module only ever writes to the destination path the caller supplies.
It never opens the original scan file for writing, and it refuses to let
the destination resolve to the original scan file itself.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Union

from geometry.scan_inspector import ScanInspectionResult


class ReportWriteError(Exception):
    """Raised when a report cannot be safely written to the requested destination."""


def build_report_dict(result: ScanInspectionResult) -> dict:
    """Build a human-readable, JSON-serializable report dict from an
    inspection result, grouped into metadata / counts / attributes /
    bounding box / warnings sections."""
    source_path = Path(result.source_path)
    metadata = {
        "source_path": str(source_path),
        "source_filename": source_path.name,
        "source_format": source_path.suffix.lstrip(".").lower() or "unknown",
        "geometry_type": result.geometry_type,
    }

    counts: dict = {}
    attributes: dict = {}
    if result.geometry_type == "mesh":
        counts["vertex_count"] = result.vertex_count
        counts["triangle_count"] = result.triangle_count
        attributes["has_vertex_normals"] = result.has_vertex_normals
        attributes["has_vertex_colors"] = result.has_vertex_colors
        attributes["has_triangle_uvs"] = result.has_triangle_uvs
        attributes["has_texture_or_material"] = result.has_texture_or_material
    else:
        counts["point_count"] = result.point_count
        attributes["has_point_colors"] = result.has_point_colors
        attributes["has_point_normals"] = result.has_point_normals

    return {
        "metadata": metadata,
        "counts": counts,
        "attributes": attributes,
        "bounding_box": result.bounding_box.to_dict() if result.bounding_box else None,
        "coordinate_units": result.coordinate_units,
        "warnings": list(result.warnings),
        "notes": list(result.notes),
    }


def write_report(
    result: ScanInspectionResult,
    destination: Union[str, Path],
    overwrite: bool = False,
) -> Path:
    """Write `result` as a JSON report to `destination`.

    Creates the destination's parent directory if it does not exist.
    Raises ReportWriteError if:
      - the destination resolves to the same file as the original scan,
      - the destination exists and is a directory,
      - the destination already exists as a file and overwrite is False,
      - the parent directory cannot be created, or the file cannot be written.

    Numeric values are written with Python's default float precision
    (sufficient to round-trip the original double-precision coordinates).
    """
    destination = Path(destination)
    source_path = Path(result.source_path)

    resolved_dest = destination.resolve()
    try:
        resolved_source = source_path.resolve()
    except OSError:
        resolved_source = source_path

    if resolved_dest == resolved_source:
        raise ReportWriteError(
            f"Refusing to write the report over the original scan file: {destination}"
        )

    if destination.exists() and destination.is_dir():
        raise ReportWriteError(f"Destination is a directory, not a file: {destination}")

    if destination.exists() and not overwrite:
        raise ReportWriteError(
            f"Report already exists at {destination}. Pass overwrite=True to replace it."
        )

    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ReportWriteError(
            f"Could not create report directory {destination.parent}: {exc}"
        ) from exc

    report_dict = build_report_dict(result)

    try:
        with open(destination, "w", encoding="utf-8") as f:
            json.dump(report_dict, f, indent=2)
    except OSError as exc:
        raise ReportWriteError(f"Could not write report to {destination}: {exc}") from exc

    return destination
