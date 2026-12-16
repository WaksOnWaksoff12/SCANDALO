"""Single-plane RANSAC segmentation of a point cloud.

Virgin 3, Stage 3A. A thin, validated wrapper around Open3D's
``PointCloud.segment_plane``. All RANSAC parameters
(``distance_threshold``, ``ransac_n``, ``num_iterations``) must be given
explicitly -- no default is presented here as "correct" for an unknown
scan, since the right values depend on the scan's (unverified) coordinate
scale and noise level.

Plane normals returned by RANSAC fitting are sign-ambiguous: the fit has
no inherent "front" side, so ``(a, b, c, d)`` and ``(-a, -b, -c, -d)``
describe the same plane equally well. This module normalizes the
returned normal to unit length but makes no claim about which way it
points; a caller doing orientation-sensitive work (see
``plane_classifier.py``) must not treat the sign alone as meaningful.

Never mutates the input cloud -- inlier/outlier clouds are new objects
built via ``select_by_index``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

import numpy as np
import open3d as o3d


class PlaneSegmentationError(Exception):
    """Raised when a point cloud cannot be safely or meaningfully RANSAC-segmented."""


@dataclass
class PlaneSegmentationResult:
    plane_model: Tuple[float, float, float, float]
    normal: Tuple[float, float, float]
    inlier_indices: List[int]
    inlier_cloud: "o3d.geometry.PointCloud"
    outlier_cloud: "o3d.geometry.PointCloud"
    inlier_count: int
    outlier_count: int
    inlier_fraction: float
    distance_threshold: float
    ransac_n: int
    num_iterations: int


def segment_single_plane(
    cloud: "o3d.geometry.PointCloud",
    distance_threshold: float,
    ransac_n: int,
    num_iterations: int,
) -> PlaneSegmentationResult:
    """Fit one plane to ``cloud`` via RANSAC and split it into inliers/outliers.

    ``inlier_indices`` are indices into ``cloud`` as given (the caller's
    own point ordering), not into any intermediate copy.

    Raises PlaneSegmentationError if ``cloud`` is not a non-empty
    PointCloud, if any RANSAC parameter is invalid (``distance_threshold``
    must be a positive finite number; ``ransac_n`` an integer >= 3 and
    <= the cloud's point count; ``num_iterations`` a positive integer),
    or if Open3D itself fails or returns a degenerate (zero-length
    normal) plane model.
    """
    if not isinstance(cloud, o3d.geometry.PointCloud):
        raise PlaneSegmentationError(
            f"Expected an open3d.geometry.PointCloud, got {type(cloud).__name__}."
        )

    point_count = len(cloud.points)
    if point_count == 0:
        raise PlaneSegmentationError("Refusing to segment an empty point cloud.")

    if (
        isinstance(distance_threshold, bool)
        or not isinstance(distance_threshold, (int, float))
        or not np.isfinite(distance_threshold)
        or distance_threshold <= 0
    ):
        raise PlaneSegmentationError(
            f"distance_threshold must be a positive finite number, got {distance_threshold!r}."
        )

    if isinstance(ransac_n, bool) or not isinstance(ransac_n, int) or ransac_n < 3:
        raise PlaneSegmentationError(f"ransac_n must be an integer >= 3, got {ransac_n!r}.")
    if ransac_n > point_count:
        raise PlaneSegmentationError(
            f"ransac_n ({ransac_n}) cannot exceed the cloud's point count ({point_count})."
        )

    if (
        isinstance(num_iterations, bool)
        or not isinstance(num_iterations, int)
        or num_iterations <= 0
    ):
        raise PlaneSegmentationError(
            f"num_iterations must be a positive integer, got {num_iterations!r}."
        )

    try:
        plane_model, inliers = cloud.segment_plane(
            distance_threshold=float(distance_threshold),
            ransac_n=ransac_n,
            num_iterations=num_iterations,
        )
    except Exception as exc:  # Open3D's own RANSAC failures are not consistently typed.
        raise PlaneSegmentationError(f"Open3D plane segmentation failed: {exc}") from exc

    a, b, c, d = (float(v) for v in plane_model)
    normal_vector = np.array([a, b, c], dtype=float)
    normal_length = np.linalg.norm(normal_vector)
    if normal_length == 0 or not np.isfinite(normal_length):
        raise PlaneSegmentationError(
            "Open3D returned a degenerate plane model (zero-length or non-finite normal)."
        )
    unit_normal = normal_vector / normal_length
    d_for_unit_normal = d / normal_length

    inlier_cloud = cloud.select_by_index(inliers)
    outlier_cloud = cloud.select_by_index(inliers, invert=True)

    inlier_count = len(inliers)
    outlier_count = point_count - inlier_count

    return PlaneSegmentationResult(
        plane_model=(
            float(unit_normal[0]),
            float(unit_normal[1]),
            float(unit_normal[2]),
            float(d_for_unit_normal),
        ),
        normal=(float(unit_normal[0]), float(unit_normal[1]), float(unit_normal[2])),
        inlier_indices=list(inliers),
        inlier_cloud=inlier_cloud,
        outlier_cloud=outlier_cloud,
        inlier_count=inlier_count,
        outlier_count=outlier_count,
        inlier_fraction=inlier_count / point_count,
        distance_threshold=float(distance_threshold),
        ransac_n=ransac_n,
        num_iterations=num_iterations,
    )
