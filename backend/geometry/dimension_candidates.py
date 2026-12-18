"""Automatic dimension-candidate detection from pairs of detected planes.

Virgin 6, Stage 6A. Pure functions only -- no file I/O, no Open3D
visualization calls, no mutation of any plane cloud.

THE CENTRAL REUSE DECISION (read before changing anything here): this
module never re-derives plane geometry from a Virgin 3 JSON report's
summary fields, for the exact reason ``measurements/plane_snapping.py``'s
own module docstring already explains -- the report stores no per-point
data, so there is no safe way to reconstruct "the real points RANSAC
assigned to plane K" from the JSON alone. Instead, every plane this
module considers must already have been through
``measurements.plane_snapping.verify_plane_correspondence()`` -- the
caller (``cli_detect_dimensions.py``, Stage 6C) does this once per plane,
against the real saved ``plane_<NN>.ply`` inlier cloud, exactly the way
``cli_measure.py`` already does for a single manual snap. This module
then works purely on the resulting, already-verified
``PlaneCorrespondence`` objects (each carrying a PCA-derived centroid,
normal, and footprint diagonal) plus their real point clouds. This is a
deliberate backward-looking dependency (``backend/geometry/`` importing
a type from ``backend/measurements/``) -- accepted so the existing,
safety-reviewed correspondence checks are reused rather than a second,
divergent copy of them being written here.

CLAUDE.md section 8 and the approved Virgin 6 architecture shape every
decision below:

* A plane normal from RANSAC fitting is sign-ambiguous (see
  ``plane_segmentation.py``); every angle test here uses the absolute
  value of a dot product between unit normals, so sign never affects a
  parallel/not-parallel decision.
* A "dimension candidate" is a FITTED-PLANE SEPARATION between two
  RANSAC-fitted, PCA-verified planes -- never a claim that it equals a
  wall width, room width, floor-to-ceiling height, or any other named
  physical dimension. Nothing here performs, or is allowed to perform,
  that kind of semantic labeling.
* Every rejected pair keeps its specific reason(s) -- "not parallel
  enough", "insufficient overlap", "degenerate separation", "low
  support" -- never silently dropped.
* A constructed dimension endpoint gets its own, new provenance label
  (``ALGORITHMICALLY_CONSTRUCTED_PROVENANCE``), deliberately NOT reusing
  Virgin 4's ``EndpointProvenance`` enum (``measurement_point.py``) --
  that enum describes a *manual* measurement's endpoint provenance
  taxonomy (observed / user-supplied / snapped-to-plane); an automatic
  dimension candidate's endpoint is a different kind of thing (built
  from TWO planes at once, never from a single user pick), so it gets
  its own, separate label rather than overloading or extending that one.

GEOMETRIC ALGORITHM, per accepted pair (i, j):

1. Parallel check: angle = arccos(|n_i . n_j|). Rejected if it exceeds
   ``angle_tolerance_deg``.
2. Shared normal: ``n_i``, sign-aligned so it does not oppose ``n_j``
   (used only for the projection math below -- it makes no new claim
   about orientation).
3. Separation: the perpendicular distance between the two planes'
   centroids along the shared normal -- ``|(centroid_j - centroid_i) .
   n_shared|``. This is the FITTED-PLANE separation; see the module-level
   caution above.
4. Degenerate-pair rejection: if separation is smaller than
   ``min_separation_multiplier`` times the RANSAC ``distance_threshold``
   that produced these planes, the pair is rejected as "likely the same
   physical surface, fit twice" rather than two distinct surfaces.
5. Spatial overlap: both planes' real inlier points are projected onto a
   2D basis perpendicular to the shared normal; each plane's own
   axis-aligned bounding box in that basis is intersected, and the
   intersection area is reported as a fraction of the SMALLER plane's own
   footprint area. This is a NumPy-only approximation (no convex hull) --
   see the module-level false-positive-risk note below.
6. Support check: each plane's own already-known
   ``reported_inlier_fraction_of_original`` (from Virgin 3's report, via
   its ``PlaneCorrespondence``) must clear ``min_support_fraction``.
7. Endpoints: for an accepted pair, two points are constructed at the
   CENTER of the overlap region, one on each plane, by reconstructing a
   3D point at that shared tangent-plane position offset along the shared
   normal to each plane's own centroid height. By construction, the
   distance between these two points equals the pair's own reported
   `separation` (checked explicitly below, not just assumed) -- this is
   the direct answer to "ensure dimension endpoints are geometrically
   consistent with the measured separation; do not display a dimension
   line whose length disagrees with the reported number."
8. Endpoint support: each constructed endpoint's nearest actual inlier
   point on its own plane is measured. Beyond
   ``endpoint_support_warning_fraction`` of that plane's own footprint
   diagonal, a warning is attached (the point is real geometry extended
   into a sparser area of that same plane). Beyond
   ``endpoint_support_rejection_fraction``, the pair is rejected outright
   -- the overlap region's own center turned out to not actually be
   backed by any nearby real scan data on at least one of the two planes.

FALSE-POSITIVE RISK, stated explicitly (never glossed over): the overlap
check in step 5 compares two AXIS-ALIGNED BOUNDING BOXES in the shared
tangent plane, not the two planes' real (possibly irregular, L-shaped,
or disconnected) point footprints. Two plane patches whose bounding boxes
overlap can still not spatially correspond at all -- e.g. two L-shaped
regions whose boxes overlap only in a corner neither patch's own points
actually cover. Step 8's endpoint-support check is the mitigation this
module actually implements for that risk (reject/flag a candidate whose
constructed endpoint, though inside the overlap box, has no real nearby
support on one of the two planes) -- it is a mitigation, not a proof:
a convex-hull-based overlap test would be more accurate but needs a new
dependency (scipy/shapely), not introduced here per the approved
no-new-dependency decision.

EXPLORATORY DEFAULT THRESHOLDS below are the project owner's explicitly
approved initial real-scan experimental parameters -- NOT validated
engineering standards, and fully overridable by every caller (the CLI,
Stage 6C, exposes each as its own flag).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import open3d as o3d

from measurements.plane_snapping import PlaneCorrespondence

# The provenance label for an automatically constructed dimension-candidate
# endpoint. Deliberately a plain string constant, not a shared enum member
# with measurements.measurement_point.EndpointProvenance -- see the module
# docstring's "central reuse decision" note on why these stay separate.
ALGORITHMICALLY_CONSTRUCTED_PROVENANCE = "algorithmically_constructed"

# Exploratory, project-owner-approved starting values (NOT validated
# engineering standards -- every one of these is a caller-overridable
# parameter, never a silently assumed "correct" default).
DEFAULT_ANGLE_TOLERANCE_DEG = 5.0
DEFAULT_MIN_OVERLAP_FRACTION = 0.20
DEFAULT_MIN_SUPPORT_FRACTION = 0.03
DEFAULT_MIN_SEPARATION_MULTIPLIER = 5.0
DEFAULT_ENDPOINT_SUPPORT_WARNING_FRACTION = 0.10
DEFAULT_ENDPOINT_SUPPORT_REJECTION_FRACTION = 0.30

# How closely a constructed endpoint pair's own distance must match the
# pair's independently computed `separation` value, as a fraction of the
# separation itself (plus a tiny absolute floor for a near-zero
# separation) -- this is an internal self-consistency check, not a
# user-facing tolerance.
_ENDPOINT_SEPARATION_CONSISTENCY_RELATIVE_TOLERANCE = 1e-6
_ENDPOINT_SEPARATION_CONSISTENCY_ABSOLUTE_FLOOR = 1e-9
_MIN_SCALE_FLOOR = 1e-9


class DimensionCandidateError(Exception):
    """Raised when dimension-candidate detection cannot be safely run."""


@dataclass(frozen=True)
class DimensionCandidateEndpoint:
    coordinate: Tuple[float, float, float]
    plane_index: int
    nearest_observed_distance: float
    provenance: str = ALGORITHMICALLY_CONSTRUCTED_PROVENANCE
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DimensionCandidate:
    plane_index_a: int
    plane_index_b: int
    parallel_angle_deg: float
    separation: float
    overlap_fraction: float
    support_fraction_a: float
    support_fraction_b: float
    rms_residual_a: float
    rms_residual_b: float
    max_abs_residual_a: float
    max_abs_residual_b: float
    classification_a: str
    classification_b: str
    endpoint_a: DimensionCandidateEndpoint
    endpoint_b: DimensionCandidateEndpoint
    warnings: Tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class RejectedPlanePair:
    plane_index_a: int
    plane_index_b: int
    reasons: Tuple[str, ...]
    evidence: Dict[str, Any] = field(default_factory=dict)


@dataclass
class DimensionCandidateDetectionResult:
    candidates: List[DimensionCandidate]
    rejected_pairs: List[RejectedPlanePair]
    plane_count: int
    pair_count_considered: int
    parameters: Dict[str, Any] = field(default_factory=dict)


def _check_in_range(name: str, value: Any, low: float, high: float) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not np.isfinite(value)
        or not (low < value <= high)
    ):
        raise DimensionCandidateError(f"{name} must be in ({low}, {high}], got {value!r}.")


def _unit_normal_or_raise(vector: Tuple[float, float, float], label: str) -> np.ndarray:
    array = np.asarray(vector, dtype=float)
    if array.shape != (3,) or not np.all(np.isfinite(array)):
        raise DimensionCandidateError(f"{label} normal is not a finite 3-vector: {vector!r}.")
    length = float(np.linalg.norm(array))
    if length == 0.0 or not np.isfinite(length) or abs(length - 1.0) > 1e-3:
        raise DimensionCandidateError(
            f"{label} normal is not a well-formed unit vector (length {length!r}): {vector!r}."
        )
    return array / length


def _tangent_basis(normal: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """An arbitrary-but-deterministic orthonormal basis (u, v) spanning
    the plane perpendicular to `normal`. Used only to flatten two planes'
    real points into a shared 2D coordinate system for the overlap test
    and endpoint construction -- not an up-axis or gravity claim
    (CLAUDE.md section 3/8)."""
    helper = np.array([1.0, 0.0, 0.0])
    if abs(float(np.dot(normal, helper))) > 0.9:
        helper = np.array([0.0, 1.0, 0.0])
    u = np.cross(normal, helper)
    u = u / np.linalg.norm(u)
    v = np.cross(normal, u)
    return u, v


def _aabb_2d(points_2d: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    return points_2d.min(axis=0), points_2d.max(axis=0)


def _overlap_fraction_2d(
    aabb_a: Tuple[np.ndarray, np.ndarray], aabb_b: Tuple[np.ndarray, np.ndarray]
) -> Tuple[float, float, float]:
    """Returns (overlap_fraction, area_a, area_b), where overlap_fraction
    is the intersection area of the two axis-aligned boxes divided by the
    SMALLER box's own area (0.0 if the boxes do not overlap at all, or if
    either box has zero area)."""
    min_a, max_a = aabb_a
    min_b, max_b = aabb_b
    area_a = float((max_a[0] - min_a[0]) * (max_a[1] - min_a[1]))
    area_b = float((max_b[0] - min_b[0]) * (max_b[1] - min_b[1]))
    if area_a <= 0.0 or area_b <= 0.0:
        return 0.0, area_a, area_b

    intersect_min = np.maximum(min_a, min_b)
    intersect_max = np.minimum(max_a, max_b)
    width = max(0.0, float(intersect_max[0] - intersect_min[0]))
    height = max(0.0, float(intersect_max[1] - intersect_min[1]))
    intersection_area = width * height
    return intersection_area / min(area_a, area_b), area_a, area_b


def _evaluate_pair(
    corr_a: PlaneCorrespondence,
    corr_b: PlaneCorrespondence,
    points_a: np.ndarray,
    points_b: np.ndarray,
    distance_threshold: float,
    angle_tolerance_deg: float,
    min_overlap_fraction: float,
    min_support_fraction: float,
    min_separation_multiplier: float,
    endpoint_support_warning_fraction: float,
    endpoint_support_rejection_fraction: float,
):
    """Returns either ("accepted", DimensionCandidate) or
    ("rejected", RejectedPlanePair). Never mutates `points_a`/`points_b`."""
    evidence: Dict[str, Any] = {}
    reasons: List[str] = []

    support_fraction_a = corr_a.reported_inlier_fraction_of_original
    support_fraction_b = corr_b.reported_inlier_fraction_of_original
    evidence["support_fraction_a"] = support_fraction_a
    evidence["support_fraction_b"] = support_fraction_b
    if support_fraction_a < min_support_fraction:
        reasons.append(
            f"plane {corr_a.plane_index} support fraction {support_fraction_a:.2%} "
            f"is below min_support_fraction {min_support_fraction:.2%}"
        )
    if support_fraction_b < min_support_fraction:
        reasons.append(
            f"plane {corr_b.plane_index} support fraction {support_fraction_b:.2%} "
            f"is below min_support_fraction {min_support_fraction:.2%}"
        )

    normal_a = _unit_normal_or_raise(corr_a.derived_normal, f"plane {corr_a.plane_index}")
    normal_b = _unit_normal_or_raise(corr_b.derived_normal, f"plane {corr_b.plane_index}")
    cosine = float(np.clip(abs(np.dot(normal_a, normal_b)), -1.0, 1.0))
    parallel_angle_deg = float(np.degrees(np.arccos(cosine)))
    evidence["parallel_angle_deg"] = parallel_angle_deg
    if parallel_angle_deg > angle_tolerance_deg:
        reasons.append(
            f"not parallel enough: {parallel_angle_deg:.2f} deg exceeds "
            f"angle_tolerance_deg {angle_tolerance_deg:.2f} deg"
        )

    if reasons:
        # Stage 1 (support + parallelism) failed -- separation/overlap
        # against a non-parallel or untrustworthy pair would not be a
        # meaningful quantity, so they are not computed at all.
        return "rejected", RejectedPlanePair(
            plane_index_a=corr_a.plane_index,
            plane_index_b=corr_b.plane_index,
            reasons=tuple(reasons),
            evidence=evidence,
        )

    centroid_a = np.array(corr_a.derived_centroid, dtype=float)
    centroid_b = np.array(corr_b.derived_centroid, dtype=float)
    # Sign-align normal_b to normal_a (RANSAC/PCA normals are
    # sign-ambiguous -- see module docstring) before averaging, so the
    # shared normal is a genuine average direction, not a cancellation.
    normal_b_aligned = normal_b if np.dot(normal_a, normal_b) >= 0 else -normal_b
    shared_normal = normal_a + normal_b_aligned
    shared_normal_length = float(np.linalg.norm(shared_normal))
    if shared_normal_length < 1e-9:
        # The two (sign-aligned) normals cancelled -- only possible here
        # if they are very nearly antiparallel, which the parallel check
        # above (using an absolute dot product) would already have let
        # through as "parallel". Fall back to normal_a alone.
        shared_normal = normal_a
        shared_normal_length = 1.0
    shared_normal = shared_normal / shared_normal_length

    separation = float(abs(np.dot(centroid_b - centroid_a, shared_normal)))
    evidence["separation"] = separation
    min_separation = min_separation_multiplier * distance_threshold
    evidence["min_separation_required"] = min_separation
    if separation < min_separation:
        reasons.append(
            f"degenerate: separation {separation:.6g} is below "
            f"min_separation {min_separation:.6g} "
            f"({min_separation_multiplier:g}x distance_threshold {distance_threshold:.6g}) "
            "-- these planes likely represent the same physical surface, fit twice"
        )
        return "rejected", RejectedPlanePair(
            plane_index_a=corr_a.plane_index,
            plane_index_b=corr_b.plane_index,
            reasons=tuple(reasons),
            evidence=evidence,
        )

    u_axis, v_axis = _tangent_basis(shared_normal)
    origin = (centroid_a + centroid_b) / 2.0

    proj_a = np.stack([(points_a - origin) @ u_axis, (points_a - origin) @ v_axis], axis=1)
    proj_b = np.stack([(points_b - origin) @ u_axis, (points_b - origin) @ v_axis], axis=1)
    aabb_a = _aabb_2d(proj_a)
    aabb_b = _aabb_2d(proj_b)

    overlap_fraction, area_a, area_b = _overlap_fraction_2d(aabb_a, aabb_b)
    evidence["overlap_fraction"] = overlap_fraction
    evidence["footprint_area_a"] = area_a
    evidence["footprint_area_b"] = area_b
    if overlap_fraction < min_overlap_fraction:
        reasons.append(
            f"insufficient overlap: {overlap_fraction:.2%} is below "
            f"min_overlap_fraction {min_overlap_fraction:.2%}"
        )
        return "rejected", RejectedPlanePair(
            plane_index_a=corr_a.plane_index,
            plane_index_b=corr_b.plane_index,
            reasons=tuple(reasons),
            evidence=evidence,
        )

    # Overlap-region center, in the shared tangent coordinates.
    min_a, max_a = aabb_a
    min_b, max_b = aabb_b
    intersect_min = np.maximum(min_a, min_b)
    intersect_max = np.minimum(max_a, max_b)
    center_uv = (intersect_min + intersect_max) / 2.0

    signed_offset_a = float(np.dot(centroid_a - origin, shared_normal))
    signed_offset_b = float(np.dot(centroid_b - origin, shared_normal))
    base_point = origin + center_uv[0] * u_axis + center_uv[1] * v_axis
    point_a = base_point + signed_offset_a * shared_normal
    point_b = base_point + signed_offset_b * shared_normal

    # Self-consistency check: by construction, point_a and point_b differ
    # only along shared_normal by exactly (signed_offset_b - signed_offset_a),
    # whose magnitude is `separation`. This is the direct enforcement of
    # "never display a dimension line whose length disagrees with the
    # reported numerical value" -- if this ever fails, it is an internal
    # geometry bug, not a data problem, so it raises rather than silently
    # reporting a mismatched pair of numbers.
    endpoint_distance = float(np.linalg.norm(point_b - point_a))
    consistency_tolerance = max(
        _ENDPOINT_SEPARATION_CONSISTENCY_RELATIVE_TOLERANCE * separation,
        _ENDPOINT_SEPARATION_CONSISTENCY_ABSOLUTE_FLOOR,
    )
    if abs(endpoint_distance - separation) > consistency_tolerance:
        raise DimensionCandidateError(
            f"Internal geometry inconsistency for plane pair "
            f"({corr_a.plane_index}, {corr_b.plane_index}): constructed endpoint "
            f"distance {endpoint_distance:.9g} does not match computed separation "
            f"{separation:.9g} (tolerance {consistency_tolerance:.3g}). Refusing to "
            "report a dimension line whose displayed length would disagree with its "
            "own numerical value."
        )

    nearest_a = float(np.min(np.linalg.norm(points_a - point_a, axis=1)))
    nearest_b = float(np.min(np.linalg.norm(points_b - point_b, axis=1)))
    evidence["endpoint_nearest_observed_distance_a"] = nearest_a
    evidence["endpoint_nearest_observed_distance_b"] = nearest_b

    pair_warnings: List[str] = []
    for label, nearest, corr in (("a", nearest_a, corr_a), ("b", nearest_b, corr_b)):
        diagonal = corr.plane_footprint_diagonal
        if diagonal <= 0:
            continue
        support_fraction = nearest / diagonal
        if support_fraction > endpoint_support_rejection_fraction:
            reasons.append(
                f"endpoint on plane {corr.plane_index} lacks nearby observed support: "
                f"nearest real point is {nearest:.6g} away "
                f"({support_fraction:.0%} of that plane's own footprint diagonal), "
                f"exceeding endpoint_support_rejection_fraction "
                f"{endpoint_support_rejection_fraction:.0%}"
            )
        elif support_fraction > endpoint_support_warning_fraction:
            pair_warnings.append(
                f"endpoint on plane {corr.plane_index} has limited nearby observed "
                f"support: nearest real point is {nearest:.6g} away "
                f"({support_fraction:.0%} of that plane's own footprint diagonal) -- "
                "treat this candidate's endpoint as extrapolated beyond dense coverage."
            )

    if reasons:
        return "rejected", RejectedPlanePair(
            plane_index_a=corr_a.plane_index,
            plane_index_b=corr_b.plane_index,
            reasons=tuple(reasons),
            evidence=evidence,
        )

    endpoint_a = DimensionCandidateEndpoint(
        coordinate=(float(point_a[0]), float(point_a[1]), float(point_a[2])),
        plane_index=corr_a.plane_index,
        nearest_observed_distance=nearest_a,
        details={"tangent_coordinate": (float(center_uv[0]), float(center_uv[1]))},
    )
    endpoint_b = DimensionCandidateEndpoint(
        coordinate=(float(point_b[0]), float(point_b[1]), float(point_b[2])),
        plane_index=corr_b.plane_index,
        nearest_observed_distance=nearest_b,
        details={"tangent_coordinate": (float(center_uv[0]), float(center_uv[1]))},
    )

    candidate = DimensionCandidate(
        plane_index_a=corr_a.plane_index,
        plane_index_b=corr_b.plane_index,
        parallel_angle_deg=parallel_angle_deg,
        separation=separation,
        overlap_fraction=overlap_fraction,
        support_fraction_a=support_fraction_a,
        support_fraction_b=support_fraction_b,
        rms_residual_a=corr_a.reported_rms_residual,
        rms_residual_b=corr_b.reported_rms_residual,
        max_abs_residual_a=corr_a.reported_max_abs_residual,
        max_abs_residual_b=corr_b.reported_max_abs_residual,
        classification_a=corr_a.reported_classification,
        classification_b=corr_b.reported_classification,
        endpoint_a=endpoint_a,
        endpoint_b=endpoint_b,
        warnings=tuple(pair_warnings),
    )
    return "accepted", candidate


def find_dimension_candidates(
    correspondences: List[PlaneCorrespondence],
    plane_clouds: Dict[int, "o3d.geometry.PointCloud"],
    distance_threshold: float,
    angle_tolerance_deg: float = DEFAULT_ANGLE_TOLERANCE_DEG,
    min_overlap_fraction: float = DEFAULT_MIN_OVERLAP_FRACTION,
    min_support_fraction: float = DEFAULT_MIN_SUPPORT_FRACTION,
    min_separation_multiplier: float = DEFAULT_MIN_SEPARATION_MULTIPLIER,
    endpoint_support_warning_fraction: float = DEFAULT_ENDPOINT_SUPPORT_WARNING_FRACTION,
    endpoint_support_rejection_fraction: float = DEFAULT_ENDPOINT_SUPPORT_REJECTION_FRACTION,
) -> DimensionCandidateDetectionResult:
    """Evaluate every unordered pair of `correspondences` and classify
    each as an accepted DimensionCandidate or a RejectedPlanePair with
    explicit reasons. Never mutates any cloud in `plane_clouds`.

    `correspondences` must each be a `PlaneCorrespondence` already
    produced by `measurements.plane_snapping.verify_plane_correspondence`
    against the real plane cloud for that same plane index (this module
    does not verify that itself -- see the module docstring's "central
    reuse decision"). `plane_clouds` must have exactly one entry per
    `correspondences` entry, keyed by `plane_index`.

    Raises DimensionCandidateError for: fewer than the required types,
    duplicate or mismatched plane indices between `correspondences` and
    `plane_clouds`, an out-of-range threshold, or (defensively) a
    degenerate plane normal that should never occur given already-verified
    correspondences.
    """
    if not isinstance(correspondences, list) or not all(
        isinstance(c, PlaneCorrespondence) for c in correspondences
    ):
        raise DimensionCandidateError(
            "correspondences must be a list of PlaneCorrespondence objects."
        )
    if not isinstance(plane_clouds, dict):
        raise DimensionCandidateError("plane_clouds must be a dict keyed by plane_index.")

    seen_indices = set()
    for corr in correspondences:
        if corr.plane_index in seen_indices:
            raise DimensionCandidateError(
                f"Duplicate plane_index {corr.plane_index} in correspondences."
            )
        seen_indices.add(corr.plane_index)

    cloud_indices = set(plane_clouds.keys())
    if cloud_indices != seen_indices:
        raise DimensionCandidateError(
            f"plane_clouds keys {sorted(cloud_indices)} do not exactly match "
            f"correspondences plane_index values {sorted(seen_indices)}."
        )
    for plane_index, cloud in plane_clouds.items():
        if not isinstance(cloud, o3d.geometry.PointCloud) or len(cloud.points) == 0:
            raise DimensionCandidateError(
                f"plane_clouds[{plane_index}] must be a non-empty open3d.geometry.PointCloud."
            )

    if (
        isinstance(distance_threshold, bool)
        or not isinstance(distance_threshold, (int, float))
        or not np.isfinite(distance_threshold)
        or distance_threshold <= 0
    ):
        raise DimensionCandidateError(
            f"distance_threshold must be a positive finite number, got {distance_threshold!r}."
        )

    _check_in_range("angle_tolerance_deg", angle_tolerance_deg, 0, 90)
    _check_in_range("min_overlap_fraction", min_overlap_fraction, 0, 1)
    _check_in_range("min_support_fraction", min_support_fraction, 0, 1)
    if (
        isinstance(min_separation_multiplier, bool)
        or not isinstance(min_separation_multiplier, (int, float))
        or not np.isfinite(min_separation_multiplier)
        or min_separation_multiplier <= 0
    ):
        raise DimensionCandidateError(
            f"min_separation_multiplier must be a positive finite number, "
            f"got {min_separation_multiplier!r}."
        )
    _check_in_range(
        "endpoint_support_warning_fraction", endpoint_support_warning_fraction, 0, 100
    )
    _check_in_range(
        "endpoint_support_rejection_fraction", endpoint_support_rejection_fraction, 0, 100
    )
    if endpoint_support_warning_fraction >= endpoint_support_rejection_fraction:
        raise DimensionCandidateError(
            "endpoint_support_warning_fraction must be strictly less than "
            f"endpoint_support_rejection_fraction, got "
            f"{endpoint_support_warning_fraction!r} >= {endpoint_support_rejection_fraction!r}."
        )

    parameters: Dict[str, Any] = {
        "distance_threshold": distance_threshold,
        "angle_tolerance_deg": angle_tolerance_deg,
        "min_overlap_fraction": min_overlap_fraction,
        "min_support_fraction": min_support_fraction,
        "min_separation_multiplier": min_separation_multiplier,
        "endpoint_support_warning_fraction": endpoint_support_warning_fraction,
        "endpoint_support_rejection_fraction": endpoint_support_rejection_fraction,
    }

    points_by_index = {
        corr.plane_index: np.asarray(plane_clouds[corr.plane_index].points)
        for corr in correspondences
    }

    candidates: List[DimensionCandidate] = []
    rejected_pairs: List[RejectedPlanePair] = []
    pair_count = 0

    for corr_a, corr_b in combinations(correspondences, 2):
        pair_count += 1
        outcome, result = _evaluate_pair(
            corr_a,
            corr_b,
            points_by_index[corr_a.plane_index],
            points_by_index[corr_b.plane_index],
            distance_threshold=distance_threshold,
            angle_tolerance_deg=angle_tolerance_deg,
            min_overlap_fraction=min_overlap_fraction,
            min_support_fraction=min_support_fraction,
            min_separation_multiplier=min_separation_multiplier,
            endpoint_support_warning_fraction=endpoint_support_warning_fraction,
            endpoint_support_rejection_fraction=endpoint_support_rejection_fraction,
        )
        if outcome == "accepted":
            candidates.append(result)
        else:
            rejected_pairs.append(result)

    return DimensionCandidateDetectionResult(
        candidates=candidates,
        rejected_pairs=rejected_pairs,
        plane_count=len(correspondences),
        pair_count_considered=pair_count,
        parameters=parameters,
    )
