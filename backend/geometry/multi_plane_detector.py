"""Iterative multi-plane detection over a point cloud.

Virgin 3, Stage 3B. Repeatedly applies Stage 3A's
``segment_single_plane`` (see ``plane_segmentation.py``) to whatever
points remain unassigned, keeping the largest plane found each round,
until an explicit stopping rule is reached. At least one of
``max_planes``, ``min_inlier_count``, or ``min_inlier_fraction`` must be
supplied -- with none given, detection could in principle keep fitting
spurious planes to noise until only ``ransac_n`` points remain, which
this module refuses to do silently.

Original-cloud point indices are tracked through every round. Each
round's RANSAC segmentation runs on a shrinking remainder cloud with its
own local indexing; this module maps every result back to indices into
the ORIGINAL cloud passed to ``detect_planes()``, so a ``DetectedPlane``'s
``inlier_indices`` are always directly usable against the caller's own
point cloud. Every original point ends up in exactly one
``DetectedPlane``'s inliers or in the final unassigned remainder -- never
both, never neither.

A fitted plane equation can be shared by multiple physically
disconnected surfaces (e.g. two separate, coplanar walls). This module
reports one connected RANSAC result per round; it makes no attempt to
split one plane equation's inliers into separate physical components --
that judgment is deferred to whoever consumes a ``DetectedPlane`` (see
``plane_classifier.py``'s own caution on this point).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import open3d as o3d

from geometry.plane_segmentation import PlaneSegmentationError, segment_single_plane


class MultiPlaneDetectionError(Exception):
    """Raised when multi-plane detection cannot be safely run."""


@dataclass
class DetectedPlane:
    plane_index: int
    plane_model: Tuple[float, float, float, float]
    normal: Tuple[float, float, float]
    inlier_indices: List[int]  # indices into the ORIGINAL input cloud
    inlier_cloud: "o3d.geometry.PointCloud"
    inlier_count: int
    inlier_fraction_of_original: float
    distance_threshold: float
    ransac_n: int
    num_iterations: int


@dataclass
class MultiPlaneDetectionResult:
    planes: List[DetectedPlane]
    unassigned_indices: List[int]  # indices into the ORIGINAL input cloud
    unassigned_cloud: "o3d.geometry.PointCloud"
    original_point_count: int
    stopping_reason: str
    parameters: Dict[str, Any] = field(default_factory=dict)


def detect_planes(
    cloud: "o3d.geometry.PointCloud",
    distance_threshold: float,
    ransac_n: int,
    num_iterations: int,
    max_planes: Optional[int] = None,
    min_inlier_count: Optional[int] = None,
    min_inlier_fraction: Optional[float] = None,
    min_remaining_points: Optional[int] = None,
) -> MultiPlaneDetectionResult:
    """Iteratively extract planes from ``cloud`` until a stopping rule fires.

    ``distance_threshold``/``ransac_n``/``num_iterations`` are passed to
    every round's ``segment_single_plane`` call unchanged (see that
    module for their validation). At least one of ``max_planes``,
    ``min_inlier_count``, ``min_inlier_fraction`` must be given.
    ``min_remaining_points`` is an optional additional floor on how few
    unassigned points may remain before stopping (detection always stops
    on its own once fewer than ``ransac_n`` points remain, regardless of
    this setting).

    A round's plane is accepted only if it meets ``min_inlier_count``
    and ``min_inlier_fraction`` (fraction is always of the ORIGINAL
    cloud, not the shrinking remainder); a round that fails either
    threshold is rejected and detection stops, leaving that round's
    points in the final unassigned remainder rather than keeping a
    sub-threshold plane.

    Raises MultiPlaneDetectionError for an invalid ``cloud`` or
    parameter, or if no stopping rule is supplied.
    """
    if not isinstance(cloud, o3d.geometry.PointCloud):
        raise MultiPlaneDetectionError(
            f"Expected an open3d.geometry.PointCloud, got {type(cloud).__name__}."
        )
    original_point_count = len(cloud.points)
    if original_point_count == 0:
        raise MultiPlaneDetectionError("Refusing to detect planes in an empty point cloud.")

    if max_planes is None and min_inlier_count is None and min_inlier_fraction is None:
        raise MultiPlaneDetectionError(
            "At least one of max_planes, min_inlier_count, or min_inlier_fraction "
            "must be supplied, or iterative plane detection has no stopping rule."
        )

    if max_planes is not None and (
        isinstance(max_planes, bool) or not isinstance(max_planes, int) or max_planes <= 0
    ):
        raise MultiPlaneDetectionError(f"max_planes must be a positive integer, got {max_planes!r}.")
    if min_inlier_count is not None and (
        isinstance(min_inlier_count, bool)
        or not isinstance(min_inlier_count, int)
        or min_inlier_count <= 0
    ):
        raise MultiPlaneDetectionError(
            f"min_inlier_count must be a positive integer, got {min_inlier_count!r}."
        )
    if min_inlier_fraction is not None and (
        isinstance(min_inlier_fraction, bool)
        or not isinstance(min_inlier_fraction, (int, float))
        or not (0 < min_inlier_fraction <= 1)
    ):
        raise MultiPlaneDetectionError(
            f"min_inlier_fraction must be a number in (0, 1], got {min_inlier_fraction!r}."
        )
    if min_remaining_points is not None and (
        isinstance(min_remaining_points, bool)
        or not isinstance(min_remaining_points, int)
        or min_remaining_points < 0
    ):
        raise MultiPlaneDetectionError(
            f"min_remaining_points must be a non-negative integer, got {min_remaining_points!r}."
        )

    parameters: Dict[str, Any] = {
        "distance_threshold": distance_threshold,
        "ransac_n": ransac_n,
        "num_iterations": num_iterations,
        "max_planes": max_planes,
        "min_inlier_count": min_inlier_count,
        "min_inlier_fraction": min_inlier_fraction,
        "min_remaining_points": min_remaining_points,
    }

    planes: List[DetectedPlane] = []
    remainder_cloud = cloud
    remainder_original_indices = list(range(original_point_count))
    stopping_reason = "insufficient_points_remaining"

    while True:
        if max_planes is not None and len(planes) >= max_planes:
            stopping_reason = "max_planes_reached"
            break
        if len(remainder_original_indices) < ransac_n:
            stopping_reason = "insufficient_points_remaining"
            break
        if (
            min_remaining_points is not None
            and len(remainder_original_indices) < min_remaining_points
        ):
            stopping_reason = "below_min_remaining_points"
            break

        try:
            result = segment_single_plane(
                remainder_cloud,
                distance_threshold=distance_threshold,
                ransac_n=ransac_n,
                num_iterations=num_iterations,
            )
        except PlaneSegmentationError as exc:
            raise MultiPlaneDetectionError(
                f"Plane segmentation failed during round {len(planes)}: {exc}"
            ) from exc

        if min_inlier_count is not None and result.inlier_count < min_inlier_count:
            stopping_reason = "plane_below_min_inlier_count"
            break
        if (
            min_inlier_fraction is not None
            and (result.inlier_count / original_point_count) < min_inlier_fraction
        ):
            stopping_reason = "plane_below_min_inlier_fraction"
            break

        local_inlier_set = set(result.inlier_indices)
        original_inlier_indices = [remainder_original_indices[i] for i in result.inlier_indices]
        local_outlier_indices = [
            i for i in range(len(remainder_original_indices)) if i not in local_inlier_set
        ]
        new_remainder_original_indices = [remainder_original_indices[i] for i in local_outlier_indices]
        new_remainder_cloud = remainder_cloud.select_by_index(local_outlier_indices)

        planes.append(
            DetectedPlane(
                plane_index=len(planes),
                plane_model=result.plane_model,
                normal=result.normal,
                inlier_indices=original_inlier_indices,
                inlier_cloud=result.inlier_cloud,
                inlier_count=result.inlier_count,
                inlier_fraction_of_original=result.inlier_count / original_point_count,
                distance_threshold=result.distance_threshold,
                ransac_n=result.ransac_n,
                num_iterations=result.num_iterations,
            )
        )

        remainder_cloud = new_remainder_cloud
        remainder_original_indices = new_remainder_original_indices

    return MultiPlaneDetectionResult(
        planes=planes,
        unassigned_indices=remainder_original_indices,
        unassigned_cloud=remainder_cloud,
        original_point_count=original_point_count,
        stopping_reason=stopping_reason,
        parameters=parameters,
    )
