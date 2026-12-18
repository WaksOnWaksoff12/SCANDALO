"""The single, explicit allowlist boundary for which scan files the web
API is permitted to serve.

Virgin 5, Stage 5A. Per CLAUDE.md section 8 and the approved Virgin 5
security requirements: only processed point clouds under
``scans/processed/`` may ever be served, the original scan files under
``scans/original/`` must be unreachable through this API under any
input, and path traversal / symlink escapes must be rejected outright,
not merely discouraged.

Design, deliberately stricter than a generic "is this path inside the
allowed directory" check:

1. A scan is identified to API callers only by a short *name* (e.g.
   ``"barracks_cloud"``), never by a filesystem path. ``validate_scan_name``
   rejects anything that is not a simple identifier (letters, digits,
   underscore, hyphen) -- no ``/``, ``\\``, ``..``, null bytes, or any
   other path metacharacter can even reach a filesystem operation.
2. ``resolve_scan_path`` builds the candidate path itself
   (``PROCESSED_SCANS_ROOT / f"{name}.ply"``), then calls ``Path.resolve()``
   -- which follows symlinks to their real target -- and requires the
   resolved file's parent directory to be *exactly* the resolved
   ``PROCESSED_SCANS_ROOT`` (not merely "somewhere underneath" it). A
   symlink inside ``scans/processed/`` that points outside it, or into
   ``scans/original/``, resolves to a different real parent and is
   rejected by this check; subdirectories of ``scans/processed/`` (e.g.
   Virgin 3's ``barracks_planes/``) are intentionally not reachable
   through this API at all -- only the top-level processed point clouds
   it lists are servable.
3. ``is_inside_original_scans_dir`` (Virgin 2's own path-name heuristic)
   is re-checked anyway, as defense in depth, in case a future change to
   ``PROCESSED_SCANS_ROOT`` or the directory layout ever made check 2
   insufficient on its own.

Nothing here reads, mutates, or otherwise touches the original scan
files; it only ever looks at ``scans/processed/``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import List

from geometry.point_cloud_writer import is_inside_original_scans_dir

# backend/web/scan_registry.py -> backend/web -> backend -> project root.
# Anchored to this file's own location (not the process's current working
# directory) so the API behaves the same regardless of where `server.py`
# is launched from.
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
PROCESSED_SCANS_ROOT = (PROJECT_ROOT / "scans" / "processed").resolve()

_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_\-]{1,128}$")


class ScanRegistryError(Exception):
    """Raised when a requested scan name/path cannot be safely resolved."""


@dataclass(frozen=True)
class ScanInfo:
    name: str
    size_bytes: int


def validate_scan_name(name: str) -> str:
    """Raises ScanRegistryError unless `name` is a simple identifier with
    no path metacharacters of any kind. This is the only input the web
    API accepts to identify a scan -- callers never supply a path."""
    if not isinstance(name, str) or not _NAME_PATTERN.match(name):
        raise ScanRegistryError(
            f"Invalid scan name {name!r}. A scan name must be 1-128 characters "
            "of letters, digits, underscore, or hyphen only."
        )
    return name


def list_available_scans() -> List[ScanInfo]:
    """Every top-level `*.ply` file directly inside `scans/processed/`
    (never a subdirectory, e.g. Virgin 3's per-plane clouds are excluded
    on purpose), whose stem also passes `validate_scan_name`. Returns an
    empty list if the directory does not exist yet."""
    if not PROCESSED_SCANS_ROOT.is_dir():
        return []

    scans: List[ScanInfo] = []
    for candidate in sorted(PROCESSED_SCANS_ROOT.glob("*.ply")):
        if not candidate.is_file():
            continue
        try:
            validate_scan_name(candidate.stem)
        except ScanRegistryError:
            # A file whose name doesn't fit our safe-identifier pattern
            # is simply not listed/servable -- not an error for the caller.
            continue
        scans.append(ScanInfo(name=candidate.stem, size_bytes=candidate.stat().st_size))
    return scans


def resolve_scan_path(name: str) -> Path:
    """Resolves `name` to an absolute, real (symlink-free) filesystem
    path inside `scans/processed/`, or raises ScanRegistryError.

    Every check here is a rejection, not a best-effort sanitization: any
    failure raises rather than silently falling back to some other path.
    """
    validate_scan_name(name)

    candidate = (PROCESSED_SCANS_ROOT / f"{name}.ply").resolve()

    # Reject unless the resolved file's parent is EXACTLY the resolved
    # processed-scans root -- not merely a descendant of it. `resolve()`
    # follows symlinks to their real target, so this also rejects a
    # symlink inside scans/processed/ pointing anywhere else (including
    # scans/original/).
    if candidate.parent != PROCESSED_SCANS_ROOT:
        raise ScanRegistryError(
            f"Scan '{name}' does not resolve to an allowed location inside "
            f"{PROCESSED_SCANS_ROOT}."
        )

    # Defense in depth: re-check the original-scans heuristic directly,
    # independent of the containment check above.
    if is_inside_original_scans_dir(candidate):
        raise ScanRegistryError(
            f"Refusing to serve a file that looks like it is inside an "
            f"'original' scan directory: {candidate}."
        )

    if not candidate.is_file():
        raise ScanRegistryError(f"Scan '{name}' was not found.")

    return candidate
