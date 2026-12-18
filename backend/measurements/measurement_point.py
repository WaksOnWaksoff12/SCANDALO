"""Measurement endpoint data structures, validation, and provenance.

Virgin 4, Stage 4A. Every ``MeasurementPoint`` carries where its coordinate
came from, using the three-way distinction CLAUDE.md section 5 draws
between observed, algorithmically reconstructed, and (eventually)
AI-inferred geometry:

* ``OBSERVED_POINT`` -- an actual point read, by index, from a real loaded
  point cloud. Directly observed geometry. Never interpolated or altered.
* ``USER_COORDINATE`` -- an arbitrary coordinate supplied directly (e.g.
  typed on the command line). Not guaranteed to lie on any observed
  surface. When a reference cloud is given, the distance from this
  coordinate to the nearest real point in it is always computed and
  recorded -- never assumed to be zero, never silently treated as "on the
  surface".
* ``PROJECTED_POINT`` -- a mathematically constructed position (e.g. a
  point projected onto a fitted plane; see ``plane_snapping.py``,
  Stage 4C). Algorithmically reconstructed geometry. Must never be
  presented as, or confused with, directly observed geometry.

Nothing in this module mutates a point cloud passed to it; every
coordinate returned is a plain Python float tuple, independent of any
Open3D object. ``backend/measurements/`` has no import relationship with
``backend/ai/`` in either direction -- manual measurement stays
structurally distinct from any future AI-assisted measurement, per
CLAUDE.md section 6.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional, Tuple

import numpy as np
import open3d as o3d


class MeasurementPointError(Exception):
    """Raised when a measurement endpoint cannot be safely constructed."""


class EndpointProvenance(Enum):
    OBSERVED_POINT = "observed_point"
    USER_COORDINATE = "user_coordinate"
    PROJECTED_POINT = "projected_point"


@dataclass(frozen=True)
class MeasurementPoint:
    coordinate: Tuple[float, float, float]
    provenance: EndpointProvenance
    source_label: str
    source_index: Optional[int] = None
    nearest_observed_distance: Optional[float] = None
    details: Dict[str, Any] = field(default_factory=dict)


def _validate_coordinate(coordinate: Any) -> Tuple[float, float, float]:
    try:
        values = tuple(float(v) for v in coordinate)
    except TypeError as exc:
        raise MeasurementPointError(
            f"Coordinate must be an iterable of 3 numeric values, got {coordinate!r}."
        ) from exc
    except ValueError as exc:
        raise MeasurementPointError(
            f"Coordinate components must be numeric, got {coordinate!r}."
        ) from exc
    if len(values) != 3:
        raise MeasurementPointError(
            f"Coordinate must have exactly 3 components, got {coordinate!r}."
        )
    if not all(np.isfinite(v) for v in values):
        raise MeasurementPointError(
            f"Coordinate must be finite (no NaN/inf component), got {values!r}."
        )
    return values


def point_from_cloud_index(
    cloud: "o3d.geometry.PointCloud", index: int, source_label: str
) -> MeasurementPoint:
    """An ``OBSERVED_POINT`` endpoint: the actual coordinate stored at
    ``index`` in ``cloud``, read verbatim -- never interpolated, snapped,
    or otherwise altered.

    Raises MeasurementPointError if ``cloud`` is not a non-empty
    PointCloud, or if ``index`` is not a valid integer in range.
    """
    if not isinstance(cloud, o3d.geometry.PointCloud):
        raise MeasurementPointError(
            f"Expected an open3d.geometry.PointCloud, got {type(cloud).__name__}."
        )
    point_count = len(cloud.points)
    if point_count == 0:
        raise MeasurementPointError("Cannot select a point from an empty point cloud.")

    if isinstance(index, bool) or not isinstance(index, (int, np.integer)):
        raise MeasurementPointError(f"index must be an integer, got {index!r}.")
    index = int(index)
    if not (0 <= index < point_count):
        raise MeasurementPointError(
            f"index {index} is out of range for a cloud of {point_count} point(s)."
        )

    coordinate = tuple(float(v) for v in np.asarray(cloud.points)[index])
    return MeasurementPoint(
        coordinate=coordinate,
        provenance=EndpointProvenance.OBSERVED_POINT,
        source_label=str(source_label),
        source_index=index,
        nearest_observed_distance=0.0,
        details={},
    )


def point_from_coordinate(
    coordinate: Any,
    source_label: str,
    reference_cloud: Optional["o3d.geometry.PointCloud"] = None,
) -> MeasurementPoint:
    """A ``USER_COORDINATE`` endpoint: an arbitrary, caller-supplied
    coordinate, not assumed to lie on any observed surface.

    If ``reference_cloud`` is given, the distance from ``coordinate`` to
    the nearest actual point in it is computed and stored in
    ``nearest_observed_distance`` (and the nearest point's index in
    ``details["nearest_reference_index"]``). With no reference cloud,
    ``nearest_observed_distance`` stays ``None`` -- this must never be
    read as "zero" or "verified on the surface".

    Raises MeasurementPointError for a malformed/non-finite coordinate,
    or an invalid/empty ``reference_cloud``.
    """
    validated = _validate_coordinate(coordinate)

    nearest_distance: Optional[float] = None
    details: Dict[str, Any] = {}

    if reference_cloud is not None:
        if not isinstance(reference_cloud, o3d.geometry.PointCloud):
            raise MeasurementPointError(
                "reference_cloud must be an open3d.geometry.PointCloud, got "
                f"{type(reference_cloud).__name__}."
            )
        if len(reference_cloud.points) == 0:
            raise MeasurementPointError("reference_cloud must not be empty.")

        points = np.asarray(reference_cloud.points)
        deltas = points - np.array(validated)
        distances = np.linalg.norm(deltas, axis=1)
        nearest_index = int(np.argmin(distances))
        nearest_distance = float(distances[nearest_index])
        details["nearest_reference_index"] = nearest_index

    return MeasurementPoint(
        coordinate=validated,
        provenance=EndpointProvenance.USER_COORDINATE,
        source_label=str(source_label),
        source_index=None,
        nearest_observed_distance=nearest_distance,
        details=details,
    )


def measurement_point_to_dict(point: MeasurementPoint) -> Dict[str, Any]:
    """Plain-dict/JSON-serializable form of a MeasurementPoint."""
    if not isinstance(point, MeasurementPoint):
        raise MeasurementPointError(f"Expected a MeasurementPoint, got {type(point).__name__}.")
    return {
        "coordinate": list(point.coordinate),
        "provenance": point.provenance.value,
        "source_label": point.source_label,
        "source_index": point.source_index,
        "nearest_observed_distance": point.nearest_observed_distance,
        "details": dict(point.details),
    }
