"""Write a processed point cloud to disk.

Virgin 2, Stage 2E (save step). Wraps Open3D's PLY point-cloud writer
with the same safety conventions as report.py and preprocessing_report.py:
refuses to write over the original scan file, refuses to silently
overwrite an existing output file, and additionally refuses a destination
that looks like it is inside a scans/original/ directory outright --
processed output belongs under scans/processed/, never alongside the
source. This is a self-contained reimplementation of those conventions;
it does not import from, or modify, report.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Union

import open3d as o3d


class PointCloudWriteError(Exception):
    """Raised when a processed point cloud cannot be safely written."""


def save_processed_point_cloud(
    cloud: "o3d.geometry.PointCloud",
    destination: Union[str, Path],
    source_scan_path: Union[str, Path],
    overwrite: bool = False,
    write_ascii: bool = False,
) -> Path:
    """Write `cloud` to `destination` as a PLY file.

    Raises PointCloudWriteError if: `cloud` is not a PointCloud or is
    empty; `destination` does not end in .ply; `destination` resolves to
    the same file as `source_scan_path`; `destination` looks like it is
    inside a scans/original/ directory (see is_inside_original_scans_dir);
    `destination` exists and is a directory; or `destination` already
    exists as a file and `overwrite` is False.
    """
    if not isinstance(cloud, o3d.geometry.PointCloud):
        raise PointCloudWriteError(
            f"Expected an open3d.geometry.PointCloud, got {type(cloud).__name__}."
        )
    if len(cloud.points) == 0:
        raise PointCloudWriteError("Refusing to write an empty point cloud.")

    destination = Path(destination)
    source_scan_path = Path(source_scan_path)

    if destination.suffix.lower() != ".ply":
        raise PointCloudWriteError(
            f"Only .ply output is supported for a processed point cloud, "
            f"got '{destination.suffix}': {destination}"
        )

    resolved_dest = destination.resolve()
    try:
        resolved_source = source_scan_path.resolve()
    except OSError:
        resolved_source = source_scan_path

    if resolved_dest == resolved_source:
        raise PointCloudWriteError(
            f"Refusing to write the processed cloud over the original scan file: {destination}"
        )

    if is_inside_original_scans_dir(resolved_dest):
        raise PointCloudWriteError(
            f"Refusing to write processed output into an 'original' scan "
            f"directory: {destination}. Processed output belongs under "
            "scans/processed/, never alongside source scans."
        )

    if destination.exists() and destination.is_dir():
        raise PointCloudWriteError(f"Destination is a directory, not a file: {destination}")

    if destination.exists() and not overwrite:
        raise PointCloudWriteError(
            f"Processed cloud already exists at {destination}. Pass overwrite=True to replace it."
        )

    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise PointCloudWriteError(
            f"Could not create output directory {destination.parent}: {exc}"
        ) from exc

    try:
        success = o3d.io.write_point_cloud(str(destination), cloud, write_ascii=write_ascii)
    except Exception as exc:  # Open3D's own write failures are not consistently typed.
        raise PointCloudWriteError(f"Open3D failed to write the point cloud: {exc}") from exc
    if not success:
        raise PointCloudWriteError(
            f"Open3D reported failure writing the point cloud to {destination}."
        )

    return destination


def is_inside_original_scans_dir(path: Union[str, Path]) -> bool:
    """True if `path` has a 'scans' component immediately followed by an
    'original' component (case-insensitive) -- i.e. it looks like
    .../scans/original/.... A heuristic based on path component names
    only, not any particular project root; shared with cli_preprocess.py
    so the same rule guards both the processed-cloud and report
    destinations."""
    parts = Path(path).parts
    return any(
        parts[i].lower() == "scans" and parts[i + 1].lower() == "original"
        for i in range(len(parts) - 1)
    )
