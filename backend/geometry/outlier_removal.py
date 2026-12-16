"""Remove statistical outliers from a point cloud.

Virgin 2, Stage 2C. Wraps Open3D's own remove_statistical_outlier rather
than any custom geometry code. Verified empirically against Open3D 0.20.0
before writing this module (see the Stage 2C engineering report):
  - remove_statistical_outlier does not mutate its input point cloud.
  - It returns the kept (inlier) point cloud plus the indices (into the
    ORIGINAL cloud) that were kept -- not the removed ones. This module
    derives the removed indices and a removed-points cloud itself, so a
    caller always has access to what was discarded, not just what was
    kept.
  - Open3D rejects nb_neighbors <= 0 and std_ratio <= 0, but with
    inconsistent exception types (RuntimeError for 0, TypeError for a
    negative int, because the C++ binding expects an unsigned value) --
    so this module validates both parameters itself for one consistent
    error type.
  - Open3D does NOT refuse an nb_neighbors that is >= the point count; it
    just produces a near-meaningless removal (every point's neighborhood
    is almost the whole cloud). This module does not block that call, but
    warns about it.

Statistical outlier removal is a blunt, parameter-sensitive tool: too
aggressive a setting can strip real but sparse structural detail (a thin
edge, a far corner) along with actual noise -- not just noise. This
module never removes points without being told to, and always reports
what and how much was removed so that is visible rather than silent.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from numbers import Integral, Real
from typing import List

import open3d as o3d

# Above this fraction of points removed, warn that this may be
# over-cleaning rather than legitimate noise removal. A tunable the
# caller can override, not a hard limit -- this module never refuses to
# remove points the caller's parameters say to remove.
DEFAULT_OVER_CLEANING_WARNING_FRACTION = 0.3


class OutlierRemovalError(Exception):
    """Raised when statistical outlier removal cannot be performed."""


@dataclass
class OutlierRemovalResult:
    point_cloud: "o3d.geometry.PointCloud"  # inliers (kept)
    removed_point_cloud: "o3d.geometry.PointCloud"  # outliers (removed)
    removed_indices: List[int]  # indices into the ORIGINAL input cloud

    nb_neighbors: int
    std_ratio: float

    point_count_before: int
    point_count_after: int
    removed_count: int
    removed_fraction: float

    warnings: List[str] = field(default_factory=list)


def remove_statistical_outliers(
    cloud: "o3d.geometry.PointCloud",
    nb_neighbors: int,
    std_ratio: float,
    over_cleaning_warning_fraction: float = DEFAULT_OVER_CLEANING_WARNING_FRACTION,
) -> OutlierRemovalResult:
    """Remove points from `cloud` whose average distance to their
    `nb_neighbors` nearest neighbors is more than `std_ratio` standard
    deviations from the cloud-wide mean.

    Does not mutate `cloud`. Raises OutlierRemovalError for an unsupported
    input type, an empty point cloud, a non-positive-int `nb_neighbors`,
    or a non-positive/non-finite `std_ratio`.
    """
    _validate_point_cloud(cloud)
    _validate_nb_neighbors(nb_neighbors)
    _validate_std_ratio(std_ratio)

    point_count_before = len(cloud.points)
    if point_count_before == 0:
        raise OutlierRemovalError("Point cloud has no points; nothing to clean.")

    try:
        cleaned, kept_indices = cloud.remove_statistical_outlier(
            nb_neighbors=int(nb_neighbors), std_ratio=float(std_ratio)
        )
    except RuntimeError as exc:
        raise OutlierRemovalError(
            f"Open3D failed to remove statistical outliers: {exc}"
        ) from exc

    kept_indices = list(kept_indices)
    kept_set = set(kept_indices)
    removed_indices = [i for i in range(point_count_before) if i not in kept_set]
    removed_point_cloud = cloud.select_by_index(kept_indices, invert=True)

    removed_count = len(removed_indices)
    removed_fraction = removed_count / point_count_before

    warnings = _build_warnings(
        nb_neighbors=nb_neighbors,
        point_count_before=point_count_before,
        removed_count=removed_count,
        removed_fraction=removed_fraction,
        over_cleaning_warning_fraction=over_cleaning_warning_fraction,
    )

    return OutlierRemovalResult(
        point_cloud=cleaned,
        removed_point_cloud=removed_point_cloud,
        removed_indices=removed_indices,
        nb_neighbors=int(nb_neighbors),
        std_ratio=float(std_ratio),
        point_count_before=point_count_before,
        point_count_after=len(cleaned.points),
        removed_count=removed_count,
        removed_fraction=removed_fraction,
        warnings=warnings,
    )


def _build_warnings(
    *,
    nb_neighbors: int,
    point_count_before: int,
    removed_count: int,
    removed_fraction: float,
    over_cleaning_warning_fraction: float,
) -> List[str]:
    warnings: List[str] = []

    if nb_neighbors >= point_count_before:
        warnings.append(
            f"nb_neighbors ({nb_neighbors}) is >= the point count "
            f"({point_count_before}); nearly every point's neighborhood "
            "covers the whole cloud, so this will barely distinguish "
            "outliers from inliers."
        )
    elif nb_neighbors < 3:
        warnings.append(
            f"nb_neighbors ({nb_neighbors}) is very small; the "
            "neighborhood statistics it produces are not very "
            "meaningful with so few neighbors."
        )

    if removed_count == 0:
        warnings.append(
            "No points were removed; nb_neighbors/std_ratio may be too "
            "lenient for this point cloud, or it may genuinely have no "
            "statistical outliers at this setting."
        )
    elif removed_fraction > over_cleaning_warning_fraction:
        warnings.append(
            f"Removed {removed_fraction:.1%} of points, above the "
            f"{over_cleaning_warning_fraction:.0%} caution threshold. This "
            "may be over-cleaning -- stripping legitimate sparse "
            "structural features (thin edges, far corners), not just "
            "noise. Review nb_neighbors/std_ratio, and inspect "
            "removed_point_cloud, before trusting this result."
        )

    return warnings


def _validate_point_cloud(cloud) -> None:
    if not isinstance(cloud, o3d.geometry.PointCloud):
        raise OutlierRemovalError(
            f"Expected an open3d.geometry.PointCloud, got {type(cloud).__name__}."
        )


def _validate_nb_neighbors(nb_neighbors) -> None:
    if isinstance(nb_neighbors, bool) or not isinstance(nb_neighbors, Integral):
        raise OutlierRemovalError(
            f"nb_neighbors must be a positive int, got {nb_neighbors!r}."
        )
    if nb_neighbors <= 0:
        raise OutlierRemovalError(
            f"nb_neighbors must be positive, got {nb_neighbors}."
        )


def _validate_std_ratio(std_ratio) -> None:
    if isinstance(std_ratio, bool) or not isinstance(std_ratio, Real):
        raise OutlierRemovalError(
            f"std_ratio must be a positive, finite number, got {std_ratio!r}."
        )
    std_ratio = float(std_ratio)
    if not math.isfinite(std_ratio):
        raise OutlierRemovalError(f"std_ratio must be finite, got {std_ratio!r}.")
    if std_ratio <= 0:
        raise OutlierRemovalError(f"std_ratio must be positive, got {std_ratio!r}.")
