"""Voxel-downsample a point cloud.

Virgin 2, Stage 2B. Wraps Open3D's own voxel_down_sample rather than any
custom geometry code. Verified empirically against Open3D 0.20.0 before
writing this module (see the Stage 2B engineering report):
  - voxel_down_sample does not mutate its input point cloud.
  - Per-point colors and normals, when present on the input, are carried
    onto the downsampled result (Open3D averages them per voxel).
  - The downsampled bounding box never exceeds the source's -- each output
    point is a position derived from points within one voxel, so it cannot
    land outside the convex region the source already occupied.
  - Open3D's own voxel_down_sample does NOT reject a non-finite voxel_size
    (NaN or +inf silently "succeed" with a nonsensical single-point
    result) -- so this module validates voxel_size itself rather than
    relying on Open3D to reject a bad value.

There is no universally "correct" voxel_size: it is a tunable the caller
must choose for their data, not something this module infers or defaults
to. Downsampling is lossy by construction -- the result approximates the
input's density, not every original point position.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from numbers import Real
from typing import List, Optional, Tuple

import numpy as np
import open3d as o3d

BoundsTuple = Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]]


class PointCloudDownsamplingError(Exception):
    """Raised when a point cloud cannot be voxel-downsampled."""


@dataclass
class DownsampleResult:
    point_cloud: "o3d.geometry.PointCloud"
    voxel_size: float

    point_count_before: int
    point_count_after: int

    bounding_box_before: Optional[BoundsTuple]
    bounding_box_after: Optional[BoundsTuple]

    had_colors: bool
    had_normals: bool
    colors_preserved: bool
    normals_preserved: bool

    warnings: List[str] = field(default_factory=list)


def downsample_point_cloud(
    cloud: "o3d.geometry.PointCloud",
    voxel_size: float,
) -> DownsampleResult:
    """Voxel-downsample `cloud` at `voxel_size`.

    Does not mutate `cloud`. Raises PointCloudDownsamplingError for an
    unsupported input type, a point cloud with no points, or a
    non-positive/non-finite `voxel_size` (explicitly validated here --
    Open3D itself only rejects <= 0, not NaN/inf).
    """
    _validate_point_cloud(cloud)
    _validate_voxel_size(voxel_size)

    point_count_before = len(cloud.points)
    if point_count_before == 0:
        raise PointCloudDownsamplingError(
            "Point cloud has no points; nothing to downsample."
        )

    bounding_box_before = _bounds(cloud)
    had_colors = cloud.has_colors()
    had_normals = cloud.has_normals()

    try:
        downsampled = cloud.voxel_down_sample(voxel_size=float(voxel_size))
    except RuntimeError as exc:
        raise PointCloudDownsamplingError(
            f"Open3D failed to downsample the point cloud: {exc}"
        ) from exc

    point_count_after = len(downsampled.points)
    bounding_box_after = _bounds(downsampled)
    colors_preserved = downsampled.has_colors()
    normals_preserved = downsampled.has_normals()

    warnings = _build_warnings(
        point_count_before=point_count_before,
        point_count_after=point_count_after,
        had_colors=had_colors,
        had_normals=had_normals,
        colors_preserved=colors_preserved,
        normals_preserved=normals_preserved,
    )

    return DownsampleResult(
        point_cloud=downsampled,
        voxel_size=float(voxel_size),
        point_count_before=point_count_before,
        point_count_after=point_count_after,
        bounding_box_before=bounding_box_before,
        bounding_box_after=bounding_box_after,
        had_colors=had_colors,
        had_normals=had_normals,
        colors_preserved=colors_preserved,
        normals_preserved=normals_preserved,
        warnings=warnings,
    )


def _build_warnings(
    *,
    point_count_before: int,
    point_count_after: int,
    had_colors: bool,
    had_normals: bool,
    colors_preserved: bool,
    normals_preserved: bool,
) -> List[str]:
    warnings: List[str] = []

    if point_count_after == 0:
        warnings.append(
            "Downsampling removed every point; voxel_size may be far too "
            "large for this point cloud's extent."
        )
    elif point_count_after >= point_count_before:
        warnings.append(
            "Downsampling did not reduce the point count; voxel_size may "
            "be smaller than this point cloud's actual point spacing, so "
            "this had no real effect."
        )

    if had_colors and not colors_preserved and point_count_after > 0:
        warnings.append(
            "Source point cloud has colors, but the downsampled cloud came "
            "back with none. Unexpected for Open3D's documented behavior; "
            "investigate before trusting this result."
        )
    if had_normals and not normals_preserved and point_count_after > 0:
        warnings.append(
            "Source point cloud has normals, but the downsampled cloud "
            "came back with none. Unexpected for Open3D's documented "
            "behavior; investigate before trusting this result."
        )

    return warnings


def _validate_point_cloud(cloud) -> None:
    if not isinstance(cloud, o3d.geometry.PointCloud):
        raise PointCloudDownsamplingError(
            f"Expected an open3d.geometry.PointCloud, got {type(cloud).__name__}."
        )


def _validate_voxel_size(voxel_size) -> None:
    if isinstance(voxel_size, bool) or not isinstance(voxel_size, Real):
        raise PointCloudDownsamplingError(
            f"voxel_size must be a positive, finite number, got {voxel_size!r}."
        )
    voxel_size = float(voxel_size)
    if not math.isfinite(voxel_size):
        raise PointCloudDownsamplingError(
            f"voxel_size must be finite, got {voxel_size!r}."
        )
    if voxel_size <= 0:
        raise PointCloudDownsamplingError(
            f"voxel_size must be positive, got {voxel_size!r}."
        )


def _bounds(geometry) -> Optional[BoundsTuple]:
    """Return (min, max, extent) as plain tuples, or None for empty
    geometry. Open3D's get_min_bound()/get_max_bound() on an empty cloud
    return a degenerate [0, 0, 0] without raising -- reporting that as a
    real bounding box would be misleading (same reasoning as
    scan_inspector._bounding_box_for; duplicated here, not imported, so
    this module has no dependency on Virgin 1 code)."""
    if len(geometry.points) == 0:
        return None
    min_bound = tuple(float(v) for v in geometry.get_min_bound())
    max_bound = tuple(float(v) for v in geometry.get_max_bound())
    extent = tuple(mx - mn for mn, mx in zip(min_bound, max_bound))
    return min_bound, max_bound, extent
