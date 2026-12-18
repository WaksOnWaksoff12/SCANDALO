"""The allowlist boundary for Virgin 6's plane/dimension artifacts --
parallel to, and reusing the safety conventions of, ``scan_registry.py``,
but for a different pair of needs:

1. Resolving the PRECOMPUTED dimension-candidate report for a scan name
   (``<name>_dimension_candidates.json``, written once by
   ``cli_detect_dimensions.py``) -- this is the only thing ever actually
   served to the browser, by ``web.dimension_routes``.
2. Validating that a path STRING recorded inside that report's own
   metadata (``plane_detection_report_path``, ``planes_dir``) is safely
   contained within ``scans/processed/`` before the server uses it,
   server-side only, to recompute a freshness/staleness hash (see
   ``geometry.dimension_candidate_report.find_staleness_mismatches``).
   This path is NEVER sent to the browser, and no route exists that
   would serve a raw plane-cloud file -- the approved Virgin 6 scope
   boundary is that the browser receives candidates and evidence only
   (Virgin 5's handoff section 11.3 already keeps raw plane-cloud files
   out of the API for manual plane-snapping; this module keeps that
   boundary intact for automatic candidates too).

Deliberately stricter than a generic "is this inside the allowed
directory" check, same reasoning as ``scan_registry.py``: every check
here is a rejection, not a best-effort sanitization.
"""

from __future__ import annotations

from pathlib import Path
from typing import Union

import web.scan_registry as scan_registry
from geometry.point_cloud_writer import is_inside_original_scans_dir
from web.scan_registry import ScanRegistryError, validate_scan_name

_DIMENSION_CANDIDATES_SUFFIX = "_dimension_candidates.json"


class PlaneArtifactRegistryError(Exception):
    """Raised when a plane/dimension artifact path cannot be safely resolved."""


def resolve_dimension_candidates_path(name: str) -> Path:
    """Resolves `name` to the absolute, real (symlink-free) path of its
    precomputed dimension-candidate report
    (`scans/processed/<name>_dimension_candidates.json`), or raises
    PlaneArtifactRegistryError.

    Mirrors `scan_registry.resolve_scan_path`'s containment check
    exactly: the resolved file's parent must be EXACTLY the resolved
    `PROCESSED_SCANS_ROOT` (not merely a descendant of it), rejecting a
    symlink that points anywhere else by construction.
    """
    try:
        validate_scan_name(name)
    except ScanRegistryError as exc:
        raise PlaneArtifactRegistryError(str(exc)) from exc

    processed_scans_root = scan_registry.PROCESSED_SCANS_ROOT
    candidate = (processed_scans_root / f"{name}{_DIMENSION_CANDIDATES_SUFFIX}").resolve()

    if candidate.parent != processed_scans_root:
        raise PlaneArtifactRegistryError(
            f"Dimension-candidate report for '{name}' does not resolve to an "
            f"allowed location inside {processed_scans_root}."
        )
    if is_inside_original_scans_dir(candidate):
        raise PlaneArtifactRegistryError(
            f"Refusing to serve a file that looks like it is inside an "
            f"'original' scan directory: {candidate}."
        )
    if not candidate.is_file():
        raise PlaneArtifactRegistryError(
            f"No dimension-candidate report is available for scan '{name}'. "
            "Run cli_detect_dimensions.py --report to generate one."
        )
    return candidate


def resolve_contained_path(raw_path: Union[str, Path], label: str) -> Path:
    """Resolves `raw_path` (a path STRING recorded inside a dimension-
    candidate report's own metadata, never a user/request-supplied
    value) and requires it to be contained somewhere within
    `PROCESSED_SCANS_ROOT` -- any depth, since a plane-detection report
    and its `planes/` directory are themselves legitimately nested
    there (e.g. `barracks_planes/`), unlike a top-level servable scan.
    Used only for a server-side freshness re-hash; the result is never
    sent to the browser. Raises PlaneArtifactRegistryError if `raw_path`
    resolves outside `PROCESSED_SCANS_ROOT`, resolves inside an
    'original' scan directory, or does not exist.
    """
    resolved = Path(raw_path).resolve()
    processed_scans_root = scan_registry.PROCESSED_SCANS_ROOT
    try:
        resolved.relative_to(processed_scans_root)
    except ValueError:
        raise PlaneArtifactRegistryError(
            f"{label} '{raw_path}' does not resolve inside the allowed "
            f"processed-scans root ({processed_scans_root})."
        ) from None
    if is_inside_original_scans_dir(resolved):
        raise PlaneArtifactRegistryError(
            f"{label} '{raw_path}' resolves inside an 'original' scan directory."
        )
    if not resolved.exists():
        raise PlaneArtifactRegistryError(f"{label} '{raw_path}' does not exist.")
    return resolved
