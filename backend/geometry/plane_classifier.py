"""Plane geometry description and conservative candidate classification.

Virgin 3, Stage 3C. Pure functions over a ``DetectedPlane`` (see
``multi_plane_detector.py``): no file I/O, no Open3D visualization
calls, no mutation of a plane's inlier cloud.

Every plane gets a geometric description regardless of classification:
centroid, axis-aligned bounding-box extent of its own inliers (NOT
automatically a validated physical dimension -- the same caveat
``scan_inspector.py`` already attaches to a bounding box), and a planar
RMS/max residual (how well the inliers actually sit on the fitted plane
-- a fit-quality metric, not a correctness guarantee of the RANSAC
result itself).

Candidate classification (floor/ceiling/wall/unclassified) requires an
EXPLICIT ``up_axis``. CLAUDE.md forbids assuming the scan's Z axis is
real-world gravity, so this module never guesses one: with no
``up_axis`` given, every plane is reported
"unclassified (no orientation reference supplied)". With one given,
classification still requires a SECOND, independent piece of evidence
beyond orientation alone, per CLAUDE.md's instruction not to classify a
plane's role from orientation alone:

* A horizontal plane (normal near-parallel to ``up_axis``) is a
  floor/ceiling CANDIDATE only if its centroid also sits near one
  extreme of the scene's own extent along ``up_axis`` (``scene_up_axis_range``,
  supplied by the caller). Horizontal alone, with no position evidence,
  stays unclassified.
* A vertical plane (normal near-perpendicular to ``up_axis``) is a wall
  CANDIDATE only if its own extent along ``up_axis`` covers a
  significant fraction of the scene's total extent along that axis.
  Vertical alone, with no extent evidence, stays unclassified.

A plane normal from RANSAC fitting is sign-ambiguous (see
``plane_segmentation.py``); every angle test here uses the absolute
value of the normal/up-axis dot product, so sign never affects a
classification decision.

A classification label is always a CANDIDATE, never a verified physical
component -- multiple disconnected physical surfaces can share one
fitted plane equation (see ``multi_plane_detector.py``'s own caution on
this point); nothing here claims a detected plane IS a specific wall or
floor, only that it resembles one geometrically.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple, Union

import numpy as np
import open3d as o3d

from geometry.multi_plane_detector import DetectedPlane

DEFAULT_HORIZONTAL_ANGLE_TOLERANCE_DEG = 15.0
DEFAULT_VERTICAL_ANGLE_TOLERANCE_DEG = 15.0
DEFAULT_POSITION_NEAR_EXTREME_FRACTION = 0.15
DEFAULT_MIN_WALL_VERTICAL_EXTENT_FRACTION = 0.3

_AXIS_VECTORS: Dict[str, Tuple[float, float, float]] = {
    "+x": (1.0, 0.0, 0.0),
    "-x": (-1.0, 0.0, 0.0),
    "+y": (0.0, 1.0, 0.0),
    "-y": (0.0, -1.0, 0.0),
    "+z": (0.0, 0.0, 1.0),
    "-z": (0.0, 0.0, -1.0),
}


class PlaneClassificationError(Exception):
    """Raised when a plane cannot be safely described or classified."""


@dataclass
class UpAxis:
    vector: Tuple[float, float, float]
    label: str


@dataclass
class PlaneGeometryDescription:
    plane_index: int
    normal: Tuple[float, float, float]
    centroid: Tuple[float, float, float]
    extent: Tuple[float, float, float]
    bounding_box_min: Tuple[float, float, float]
    bounding_box_max: Tuple[float, float, float]
    inlier_count: int
    inlier_fraction_of_original: float
    rms_residual: float
    max_abs_residual: float
    classification: str
    classification_evidence: Dict[str, Any] = field(default_factory=dict)
    up_axis_label: Optional[str] = None


def parse_up_axis(spec: Union[str, Tuple[float, float, float]]) -> UpAxis:
    """Parse an up-axis specification: one of "+x"/"-x"/"+y"/"-y"/"+z"/"-z"
    (case-insensitive), or a non-zero, finite 3-component vector (which
    is normalized to unit length). Raises PlaneClassificationError on
    anything else."""
    if isinstance(spec, str):
        key = spec.strip().lower()
        if key not in _AXIS_VECTORS:
            raise PlaneClassificationError(
                f"Unknown up_axis '{spec}'. Expected one of "
                f"{sorted(_AXIS_VECTORS)} or a 3-component vector."
            )
        return UpAxis(vector=_AXIS_VECTORS[key], label=key)

    try:
        vector = tuple(float(v) for v in spec)
    except (TypeError, ValueError) as exc:
        raise PlaneClassificationError(
            f"up_axis must be a string like '+z' or a 3-component vector, got {spec!r}."
        ) from exc
    if len(vector) != 3:
        raise PlaneClassificationError(
            f"up_axis vector must have exactly 3 components, got {spec!r}."
        )
    length = np.linalg.norm(vector)
    if length == 0 or not np.isfinite(length):
        raise PlaneClassificationError(
            f"up_axis vector must be non-zero and finite, got {spec!r}."
        )
    unit_vector = tuple(float(v / length) for v in vector)
    label = f"({unit_vector[0]:.3f}, {unit_vector[1]:.3f}, {unit_vector[2]:.3f})"
    return UpAxis(vector=unit_vector, label=label)


def compute_scene_up_axis_range(
    cloud: "o3d.geometry.PointCloud", up_axis: UpAxis
) -> Tuple[float, float]:
    """The (min, max) projection of every point in `cloud` onto `up_axis`.

    Intended to be computed once from the ORIGINAL scan cloud (not a
    single detected plane's inliers) and passed as `scene_up_axis_range`
    to describe_plane()/describe_detected_planes(), so position-based
    classification evidence is relative to the whole structure.
    """
    if not isinstance(cloud, o3d.geometry.PointCloud):
        raise PlaneClassificationError(
            f"Expected an open3d.geometry.PointCloud, got {type(cloud).__name__}."
        )
    points = np.asarray(cloud.points)
    if len(points) == 0:
        raise PlaneClassificationError(
            "Refusing to compute a scene up-axis range from an empty point cloud."
        )
    projections = points @ np.array(up_axis.vector)
    return float(projections.min()), float(projections.max())


def describe_plane(
    plane: DetectedPlane,
    up_axis: Optional[UpAxis] = None,
    scene_up_axis_range: Optional[Tuple[float, float]] = None,
    horizontal_angle_tolerance_deg: float = DEFAULT_HORIZONTAL_ANGLE_TOLERANCE_DEG,
    vertical_angle_tolerance_deg: float = DEFAULT_VERTICAL_ANGLE_TOLERANCE_DEG,
    position_near_extreme_fraction: float = DEFAULT_POSITION_NEAR_EXTREME_FRACTION,
    min_wall_vertical_extent_fraction: float = DEFAULT_MIN_WALL_VERTICAL_EXTENT_FRACTION,
) -> PlaneGeometryDescription:
    """Describe one DetectedPlane's geometry, and classify it as a
    candidate role only when `up_axis` (and, for most branches,
    `scene_up_axis_range`) supply enough evidence -- otherwise it stays
    unclassified. See the module docstring for the exact evidence rules.

    Raises PlaneClassificationError for an invalid `plane`, an empty
    inlier cloud, an invalid `scene_up_axis_range` (must be
    (min, max) with min <= max, both finite), or an out-of-range
    threshold.
    """
    if not isinstance(plane, DetectedPlane):
        raise PlaneClassificationError(f"Expected a DetectedPlane, got {type(plane).__name__}.")

    points = np.asarray(plane.inlier_cloud.points)
    if len(points) == 0:
        raise PlaneClassificationError(
            f"Plane {plane.plane_index} has an empty inlier cloud; cannot describe it."
        )

    if scene_up_axis_range is not None:
        if (
            not isinstance(scene_up_axis_range, (tuple, list))
            or len(scene_up_axis_range) != 2
        ):
            raise PlaneClassificationError(
                f"scene_up_axis_range must be a (min, max) pair, got {scene_up_axis_range!r}."
            )
        scene_min_check, scene_max_check = scene_up_axis_range
        if (
            not np.isfinite(scene_min_check)
            or not np.isfinite(scene_max_check)
            or scene_min_check > scene_max_check
        ):
            raise PlaneClassificationError(
                f"scene_up_axis_range must be finite with min <= max, got {scene_up_axis_range!r}."
            )

    for name, value, low, high in (
        ("horizontal_angle_tolerance_deg", horizontal_angle_tolerance_deg, 0, 45),
        ("vertical_angle_tolerance_deg", vertical_angle_tolerance_deg, 0, 45),
        ("position_near_extreme_fraction", position_near_extreme_fraction, 0, 0.5),
        ("min_wall_vertical_extent_fraction", min_wall_vertical_extent_fraction, 0, 1),
    ):
        if not np.isfinite(value) or not (low < value <= high):
            raise PlaneClassificationError(
                f"{name} must be in ({low}, {high}], got {value!r}."
            )

    centroid = points.mean(axis=0)
    min_bound = points.min(axis=0)
    max_bound = points.max(axis=0)
    extent = max_bound - min_bound

    a, b, c, d = plane.plane_model
    residuals = points @ np.array([a, b, c]) + d
    rms_residual = float(np.sqrt(np.mean(residuals**2)))
    max_abs_residual = float(np.max(np.abs(residuals)))

    classification = "unclassified (no orientation reference supplied)"
    evidence: Dict[str, Any] = {}
    up_axis_label: Optional[str] = None

    if up_axis is not None:
        up_axis_label = up_axis.label
        up_vector = np.array(up_axis.vector)
        normal_vector = np.array(plane.normal)
        cosine_to_up = float(np.clip(abs(np.dot(normal_vector, up_vector)), -1.0, 1.0))
        angle_to_up_deg = float(np.degrees(np.arccos(cosine_to_up)))
        evidence["angle_to_up_axis_deg"] = angle_to_up_deg

        is_horizontal = angle_to_up_deg <= horizontal_angle_tolerance_deg
        is_vertical = abs(angle_to_up_deg - 90.0) <= vertical_angle_tolerance_deg

        projections_along_up = points @ up_vector
        plane_up_min = float(projections_along_up.min())
        plane_up_max = float(projections_along_up.max())
        vertical_extent_along_up = plane_up_max - plane_up_min
        evidence["vertical_extent_along_up_axis"] = vertical_extent_along_up

        if is_horizontal and scene_up_axis_range is not None:
            scene_min, scene_max = float(scene_up_axis_range[0]), float(scene_up_axis_range[1])
            scene_span = scene_max - scene_min
            position_along_up = float(np.dot(centroid, up_vector))
            evidence["position_along_up_axis"] = position_along_up
            evidence["scene_up_axis_range"] = (scene_min, scene_max)
            if scene_span > 0:
                near_min = (position_along_up - scene_min) <= position_near_extreme_fraction * scene_span
                near_max = (scene_max - position_along_up) <= position_near_extreme_fraction * scene_span
                if near_min and not near_max:
                    classification = "floor_candidate"
                    evidence["reason"] = (
                        "horizontal orientation and position near the low extreme of up_axis"
                    )
                elif near_max and not near_min:
                    classification = "ceiling_candidate"
                    evidence["reason"] = (
                        "horizontal orientation and position near the high extreme of up_axis"
                    )
                else:
                    classification = "unclassified (horizontal orientation but ambiguous vertical position)"
            else:
                classification = "unclassified (horizontal orientation but scene has zero extent along up_axis)"
        elif is_horizontal:
            classification = (
                "unclassified (horizontal orientation but no scene_up_axis_range "
                "supplied for position evidence)"
            )
        elif is_vertical and scene_up_axis_range is not None:
            scene_min, scene_max = float(scene_up_axis_range[0]), float(scene_up_axis_range[1])
            scene_span = scene_max - scene_min
            evidence["scene_up_axis_range"] = (scene_min, scene_max)
            if scene_span > 0:
                vertical_extent_fraction = vertical_extent_along_up / scene_span
                evidence["vertical_extent_fraction_of_scene"] = vertical_extent_fraction
                if vertical_extent_fraction >= min_wall_vertical_extent_fraction:
                    classification = "wall_candidate"
                    evidence["reason"] = (
                        f"vertical orientation and vertical extent covers "
                        f"{vertical_extent_fraction:.0%} of the scene's extent along up_axis"
                    )
                else:
                    classification = (
                        "unclassified (vertical orientation but insufficient "
                        "vertical extent for wall candidate)"
                    )
            else:
                classification = "unclassified (vertical orientation but scene has zero extent along up_axis)"
        elif is_vertical:
            classification = (
                "unclassified (vertical orientation but no scene_up_axis_range "
                "supplied for extent evidence)"
            )
        else:
            classification = "unclassified (oblique orientation, neither horizontal nor vertical within tolerance)"

    return PlaneGeometryDescription(
        plane_index=plane.plane_index,
        normal=plane.normal,
        centroid=(float(centroid[0]), float(centroid[1]), float(centroid[2])),
        extent=(float(extent[0]), float(extent[1]), float(extent[2])),
        bounding_box_min=(float(min_bound[0]), float(min_bound[1]), float(min_bound[2])),
        bounding_box_max=(float(max_bound[0]), float(max_bound[1]), float(max_bound[2])),
        inlier_count=plane.inlier_count,
        inlier_fraction_of_original=plane.inlier_fraction_of_original,
        rms_residual=rms_residual,
        max_abs_residual=max_abs_residual,
        classification=classification,
        classification_evidence=evidence,
        up_axis_label=up_axis_label,
    )


def describe_detected_planes(
    planes,
    up_axis: Optional[UpAxis] = None,
    scene_up_axis_range: Optional[Tuple[float, float]] = None,
    **thresholds,
):
    """Apply describe_plane() to every plane in `planes`, in order."""
    return [
        describe_plane(
            plane,
            up_axis=up_axis,
            scene_up_axis_range=scene_up_axis_range,
            **thresholds,
        )
        for plane in planes
    ]
