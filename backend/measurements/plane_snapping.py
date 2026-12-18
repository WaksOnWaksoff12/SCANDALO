"""Snapping a raw measurement pick to a Virgin 3 detected plane.

Virgin 4, Stage 4C.

IMPORTANT finding from inspecting Virgin 3's actual output (this is why
this module is shaped the way it is): ``plane_detection_report.py``'s
JSON report is a SUMMARY. It stores a plane's normal, centroid, extent,
RMS/max residual, inlier COUNT, and classification -- it does NOT store
``inlier_indices`` or any per-point coordinate. There is therefore no way
to reconstruct "the actual points RANSAC assigned to this plane" from a
JSON report alone, and re-deriving plane membership by re-thresholding
the original cloud against the report's summary normal/centroid would
not necessarily reproduce the same inlier set multi_plane_detector.py
actually found (a point can be geometrically close to plane K's equation
while having been consumed by an earlier plane in the iterative process --
see that module's own docstring). Re-running detect_planes() is also not
an option: Virgin 3's own handoff documents RANSAC as stochastic, so a
fresh run is not guaranteed to reproduce the plane described in a saved
report.

So, per the approved correction: snapping here NEVER re-runs RANSAC,
never substitutes another cloud, and never invents inlier geometry from
summary statistics alone. Instead it requires the ACTUAL saved inlier
point cloud for the chosen plane -- the ``plane_<index>.ply`` file
``cli_detect_planes.py --save-planes-dir`` already writes, which holds
the real, observed points RANSAC assigned to that plane in that run. The
JSON report is still required alongside it, but only for:

1. Source-identity cross-checks (``verify_plane_correspondence``): the
   report's own recorded source path must match the point cloud being
   measured in; the loaded plane cloud's point count must match the
   report's recorded inlier count for that plane index; and a normal
   freshly derived from the loaded plane cloud (via PCA) must be
   geometrically consistent (within an angle tolerance) with the
   report's recorded normal. Any mismatch REJECTS the snap outright
   (raises) rather than merely warning, per the approved correction.
2. Quality-indicator context (rms_residual, max_abs_residual,
   inlier_fraction_of_original, classification) carried through for
   Stage 4D's reporting -- never used here as a calibrated accuracy
   bound, only as plane-fit-quality context (see measurement_quality.py).

The plane geometry actually used for projection (centroid + normal) is
derived fresh from the real, loaded inlier points via Principal
Component Analysis -- a conventional, auditable geometric method
(CLAUDE.md section 8) -- rather than reconstructed from the JSON
summary's centroid/normal fields, which were never guaranteed to
describe an exact plane equation (RANSAC's 3-point/threshold fit does
not guarantee the reported centroid lies exactly on it).

Two snap modes, each clearly provenance-labeled (never interchangeable):

* "nearest" -- the nearest ACTUAL point within the real, loaded plane
  inlier cloud. Still directly observed geometry (``OBSERVED_POINT``).
* "projected" -- the mathematical projection of the raw pick onto the
  PCA-fitted plane through the real inlier points. Algorithmically
  reconstructed geometry (``PROJECTED_POINT``), never presented as
  observed.

Nothing here mutates the plane cloud, the report, or the raw point.

IMPORTANT QUALIFICATION, added after a safety review: the checks in
``verify_plane_correspondence`` (source path, inlier count, a PCA-derived
normal, centroid, and extent) are consistency heuristics built only from
what the report and the loaded plane cloud actually carry. Together they
make an accidental mismatch very unlikely, but they are not a
cryptographic proof of identity -- there is no stored hash or per-point
identity check available, because Virgin 3's JSON report does not
persist per-point data at all (see above). A different plane cloud that
happened to coincidentally match on source path, inlier count, normal
direction, centroid position, and spatial extent could still pass. This
is stated here rather than glossed over.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Tuple, Union

import numpy as np
import open3d as o3d

from measurements.measurement_point import EndpointProvenance, MeasurementPoint

DEFAULT_ANGLE_CONSISTENCY_TOLERANCE_DEG = 10.0
DEFAULT_CENTROID_CONSISTENCY_TOLERANCE_FRACTION = 0.05
DEFAULT_EXTENT_CONSISTENCY_TOLERANCE_FRACTION = 0.10
_MIN_SCALE_FLOOR = 1e-9

_VALID_SNAP_MODES = ("nearest", "projected")


class PlaneSnapError(Exception):
    """Raised when a plane cannot be safely verified or snapped to.

    Per the approved Virgin 4 correction: this is raised (the operation
    is rejected) whenever source or index correspondence between the
    loaded plane cloud and the report's recorded plane entry cannot be
    established -- never reduced to a warning.
    """


@dataclass(frozen=True)
class PlaneCorrespondence:
    plane_index: int
    derived_centroid: Tuple[float, float, float]
    derived_normal: Tuple[float, float, float]
    angle_to_reported_normal_deg: float
    plane_cloud_point_count: int
    plane_footprint_diagonal: float
    reported_rms_residual: float
    reported_max_abs_residual: float
    reported_inlier_fraction_of_original: float
    reported_classification: str


def _pca_centroid_and_normal(points: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    centroid = points.mean(axis=0)
    centered = points - centroid
    covariance = centered.T @ centered / len(points)
    eigenvalues, eigenvectors = np.linalg.eigh(covariance)
    normal = eigenvectors[:, 0]  # eigh returns ascending eigenvalues
    norm_length = np.linalg.norm(normal)
    if norm_length == 0 or not np.isfinite(norm_length):
        raise PlaneSnapError(
            "Could not derive a well-defined plane normal from the loaded "
            "plane cloud (degenerate point distribution)."
        )
    return centroid, normal / norm_length


def _resolve_path_safely(path: Union[str, Path]) -> Path:
    path = Path(path)
    try:
        return path.resolve()
    except OSError:
        return path


def _find_plane_entry(report: Dict[str, Any], plane_index: int) -> Dict[str, Any]:
    try:
        planes = report["planes"]
    except (KeyError, TypeError) as exc:
        raise PlaneSnapError(
            "report is missing a 'planes' list; this does not look like a "
            "plane-detection report produced by plane_detection_report.py."
        ) from exc
    for entry in planes:
        if entry.get("plane_index") == plane_index:
            return entry
    raise PlaneSnapError(
        f"No plane with plane_index={plane_index} found in the supplied report "
        f"(report describes {len(planes)} plane(s))."
    )


def verify_plane_correspondence(
    plane_cloud: "o3d.geometry.PointCloud",
    report: Dict[str, Any],
    plane_index: int,
    scan_path: Union[str, Path],
    angle_tolerance_deg: float = DEFAULT_ANGLE_CONSISTENCY_TOLERANCE_DEG,
    centroid_tolerance_fraction: float = DEFAULT_CENTROID_CONSISTENCY_TOLERANCE_FRACTION,
    extent_tolerance_fraction: float = DEFAULT_EXTENT_CONSISTENCY_TOLERANCE_FRACTION,
) -> PlaneCorrespondence:
    """Verify that ``plane_cloud`` plausibly IS the real inlier cloud
    that ``report``'s entry for ``plane_index`` describes, for the point
    cloud being measured at ``scan_path``.

    Five independent checks, ALL must pass, or this raises
    PlaneSnapError (reject, not warn), per the approved correction:

    1. ``report["metadata"]["source_path"]`` resolves to the same file
       as ``scan_path``.
    2. ``len(plane_cloud.points)`` equals the report entry's recorded
       ``inlier_count`` for ``plane_index``.
    3. A plane normal freshly derived from ``plane_cloud`` via PCA is
       within ``angle_tolerance_deg`` of the report entry's recorded
       normal (normal sign is ambiguous -- see plane_segmentation.py --
       so the comparison uses the absolute dot product).
    4. The centroid of ``plane_cloud`` is within
       ``centroid_tolerance_fraction`` of the plane's own scale (the
       larger of the report's recorded extent and the loaded cloud's own
       footprint) of the report entry's recorded centroid.
    5. The spatial extent (bounding-box diagonal) of ``plane_cloud`` is
       within ``extent_tolerance_fraction`` of the report entry's
       recorded extent.

    These five checks together make an accidental mismatch very
    unlikely but, as the module docstring states, are not a
    cryptographic proof of identity -- see that docstring for the exact
    qualification. Never re-runs plane detection, never substitutes
    another cloud, and never fabricates inlier geometry: a plane cloud
    that fails any check is rejected outright, not worked around.
    """
    if not isinstance(plane_cloud, o3d.geometry.PointCloud):
        raise PlaneSnapError(
            f"Expected an open3d.geometry.PointCloud for plane_cloud, got "
            f"{type(plane_cloud).__name__}."
        )
    point_count = len(plane_cloud.points)
    if point_count == 0:
        raise PlaneSnapError("plane_cloud is empty; cannot verify or snap to it.")

    for name, value, low, high in (
        ("angle_tolerance_deg", angle_tolerance_deg, 0, 45),
        ("centroid_tolerance_fraction", centroid_tolerance_fraction, 0, 1.0),
        ("extent_tolerance_fraction", extent_tolerance_fraction, 0, 2.0),
    ):
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not np.isfinite(value)
            or not (low < value <= high)
        ):
            raise PlaneSnapError(f"{name} must be in ({low}, {high}], got {value!r}.")

    entry = _find_plane_entry(report, plane_index)

    try:
        metadata = report["metadata"]
        reported_source_path = metadata["source_path"]
    except (KeyError, TypeError) as exc:
        raise PlaneSnapError(
            "report is missing metadata.source_path; cannot verify source "
            "correspondence."
        ) from exc

    resolved_reported = _resolve_path_safely(reported_source_path)
    resolved_requested = _resolve_path_safely(scan_path)
    if resolved_reported != resolved_requested:
        raise PlaneSnapError(
            "Source mismatch: the plane-detection report was generated from "
            f"'{reported_source_path}', but the point cloud being measured is "
            f"'{scan_path}'. Refusing to snap to a plane detected on a "
            "different source file."
        )

    try:
        reported_inlier_count = int(entry["inlier_count"])
        reported_normal = np.array(entry["normal"], dtype=float)
        reported_centroid = np.array(entry["centroid"], dtype=float)
        reported_extent = np.array(entry["extent"], dtype=float)
        reported_rms_residual = float(entry["rms_residual"])
        reported_max_abs_residual = float(entry["max_abs_residual"])
        reported_inlier_fraction = float(entry["inlier_fraction_of_original"])
        reported_classification = str(entry["classification"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PlaneSnapError(
            f"Plane entry {plane_index} in the report is missing or has "
            f"malformed required fields: {exc}"
        ) from exc

    if point_count != reported_inlier_count:
        raise PlaneSnapError(
            f"Inlier-count mismatch for plane {plane_index}: the loaded plane "
            f"cloud has {point_count} point(s), but the report recorded "
            f"{reported_inlier_count}. Refusing to snap to a plane cloud that "
            "does not match the report it is claimed to come from."
        )

    points = np.asarray(plane_cloud.points)
    derived_centroid, derived_normal = _pca_centroid_and_normal(points)
    derived_bbox_min = points.min(axis=0)
    derived_bbox_max = points.max(axis=0)
    derived_extent_vector = derived_bbox_max - derived_bbox_min
    plane_footprint_diagonal = float(np.linalg.norm(derived_extent_vector))

    reported_normal_length = np.linalg.norm(reported_normal)
    if reported_normal_length == 0 or not np.isfinite(reported_normal_length):
        raise PlaneSnapError(
            f"Plane entry {plane_index}'s recorded normal is degenerate: "
            f"{entry.get('normal')!r}."
        )
    reported_unit_normal = reported_normal / reported_normal_length

    cosine = float(np.clip(abs(np.dot(derived_normal, reported_unit_normal)), -1.0, 1.0))
    angle_deg = float(np.degrees(np.arccos(cosine)))
    if angle_deg > angle_tolerance_deg:
        raise PlaneSnapError(
            f"Geometric-consistency check failed for plane {plane_index}: the "
            f"normal derived from the loaded plane cloud differs from the "
            f"report's recorded normal by {angle_deg:.2f} degrees "
            f"(tolerance: {angle_tolerance_deg} degrees). Refusing to snap to "
            "a plane cloud that does not plausibly match the report entry."
        )

    reported_extent_diagonal = float(np.linalg.norm(reported_extent))
    correspondence_scale = max(reported_extent_diagonal, plane_footprint_diagonal, _MIN_SCALE_FLOOR)

    centroid_distance = float(np.linalg.norm(derived_centroid - reported_centroid))
    centroid_tolerance = max(centroid_tolerance_fraction * correspondence_scale, _MIN_SCALE_FLOOR)
    if centroid_distance > centroid_tolerance:
        raise PlaneSnapError(
            f"Geometric-consistency check failed for plane {plane_index}: the "
            f"centroid derived from the loaded plane cloud is {centroid_distance:.6g} "
            f"away from the report's recorded centroid (tolerance: "
            f"{centroid_tolerance:.6g}, {centroid_tolerance_fraction:.0%} of the "
            "plane's own scale). Refusing to snap to a plane cloud that does not "
            "plausibly match the report entry."
        )

    extent_difference = abs(plane_footprint_diagonal - reported_extent_diagonal)
    extent_tolerance = max(extent_tolerance_fraction * max(reported_extent_diagonal, _MIN_SCALE_FLOOR), _MIN_SCALE_FLOOR)
    if extent_difference > extent_tolerance:
        raise PlaneSnapError(
            f"Geometric-consistency check failed for plane {plane_index}: the "
            f"loaded plane cloud's own bounding-box diagonal "
            f"({plane_footprint_diagonal:.6g}) differs from the report's recorded "
            f"extent diagonal ({reported_extent_diagonal:.6g}) by more than "
            f"{extent_tolerance_fraction:.0%}. Refusing to snap to a plane cloud "
            "that does not plausibly match the report entry."
        )

    return PlaneCorrespondence(
        plane_index=plane_index,
        derived_centroid=(float(derived_centroid[0]), float(derived_centroid[1]), float(derived_centroid[2])),
        derived_normal=(float(derived_normal[0]), float(derived_normal[1]), float(derived_normal[2])),
        angle_to_reported_normal_deg=angle_deg,
        plane_cloud_point_count=point_count,
        plane_footprint_diagonal=plane_footprint_diagonal,
        reported_rms_residual=reported_rms_residual,
        reported_max_abs_residual=reported_max_abs_residual,
        reported_inlier_fraction_of_original=reported_inlier_fraction,
        reported_classification=reported_classification,
    )


def snap_to_plane(
    point: MeasurementPoint,
    plane_cloud: "o3d.geometry.PointCloud",
    correspondence: PlaneCorrespondence,
    mode: str,
    source_label: str,
) -> MeasurementPoint:
    """Snap ``point`` to the plane described by ``correspondence``
    (produced by ``verify_plane_correspondence`` against the SAME
    ``plane_cloud``), using ``mode``:

    * "nearest": returns the nearest actual point in ``plane_cloud``
      (OBSERVED_POINT provenance; zero geometry invention).
    * "projected": returns the mathematical projection of ``point`` onto
      the PCA-fitted plane through ``plane_cloud``'s real points
      (PROJECTED_POINT provenance; algorithmically reconstructed,
      clearly labeled as such).

    Never mutates ``point`` or ``plane_cloud``. Raises PlaneSnapError for
    an invalid ``point``/``plane_cloud``/``mode``.
    """
    if not isinstance(point, MeasurementPoint):
        raise PlaneSnapError(f"Expected a MeasurementPoint, got {type(point).__name__}.")
    if not isinstance(plane_cloud, o3d.geometry.PointCloud):
        raise PlaneSnapError(
            f"Expected an open3d.geometry.PointCloud for plane_cloud, got "
            f"{type(plane_cloud).__name__}."
        )
    if len(plane_cloud.points) == 0:
        raise PlaneSnapError("plane_cloud is empty; cannot snap to it.")
    if mode not in _VALID_SNAP_MODES:
        raise PlaneSnapError(f"mode must be one of {_VALID_SNAP_MODES}, got {mode!r}.")

    raw_coordinate = np.array(point.coordinate, dtype=float)
    points = np.asarray(plane_cloud.points)

    if mode == "nearest":
        distances = np.linalg.norm(points - raw_coordinate, axis=1)
        nearest_index = int(np.argmin(distances))
        snapped_coordinate = tuple(float(v) for v in points[nearest_index])
        displacement = float(distances[nearest_index])
        return MeasurementPoint(
            coordinate=snapped_coordinate,
            provenance=EndpointProvenance.OBSERVED_POINT,
            source_label=str(source_label),
            source_index=nearest_index,
            nearest_observed_distance=0.0,
            details={
                "snap_mode": "nearest",
                "plane_index": correspondence.plane_index,
                "source_coordinate": tuple(point.coordinate),
                "snap_displacement": displacement,
            },
        )

    # mode == "projected"
    centroid = np.array(correspondence.derived_centroid, dtype=float)
    normal = np.array(correspondence.derived_normal, dtype=float)
    signed_distance_to_plane = float(np.dot(raw_coordinate - centroid, normal))
    projected_coordinate = raw_coordinate - signed_distance_to_plane * normal

    distances_to_real_points = np.linalg.norm(points - projected_coordinate, axis=1)
    nearest_real_point_distance = float(np.min(distances_to_real_points))

    return MeasurementPoint(
        coordinate=tuple(float(v) for v in projected_coordinate),
        provenance=EndpointProvenance.PROJECTED_POINT,
        source_label=str(source_label),
        source_index=None,
        nearest_observed_distance=nearest_real_point_distance,
        details={
            "snap_mode": "projected",
            "plane_index": correspondence.plane_index,
            "source_coordinate": tuple(point.coordinate),
            "snap_displacement": abs(signed_distance_to_plane),
            "projection_plane_centroid": correspondence.derived_centroid,
            "projection_plane_normal": correspondence.derived_normal,
        },
    )
