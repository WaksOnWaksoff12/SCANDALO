"""Non-mutating Euclidean point-to-point distance measurement.

Virgin 4, Stage 4B. Operates purely on ``MeasurementPoint`` endpoints
(``measurement_point.py``, Stage 4A) -- plain float coordinates, no
Open3D geometry object is touched here, so nothing in this module can
mutate a point cloud.

Per CLAUDE.md sections 3 and 8, the distance, per-axis deltas, and
midpoint reported here are always in the scan's own UNVERIFIED
coordinate units: no unit label, no metric/imperial conversion, and no
claim of physical (centimeter/millimeter) accuracy is made anywhere in
this module. A distance computed here is a raw geometric number between
two specific endpoints -- see each endpoint's own ``provenance`` (Stage
4A) for whether it is directly observed, a supplied coordinate, or an
algorithmically projected position.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

import numpy as np

from measurements.measurement_point import MeasurementPoint, MeasurementPointError

COORDINATE_UNITS_UNVERIFIED_NOTE = (
    "Coordinate units are unverified. This distance, these per-axis "
    "deltas, and this midpoint are raw geometric numbers in the scan's "
    "own coordinate space -- do not assume meters or centimeters."
)


class DistanceMeasurementError(Exception):
    """Raised when a point-to-point distance cannot be safely computed."""


@dataclass(frozen=True)
class PointToPointMeasurement:
    point_a: MeasurementPoint
    point_b: MeasurementPoint
    distance: float
    delta: Tuple[float, float, float]
    midpoint: Tuple[float, float, float]
    coordinate_units: str = "unverified"


def _require_measurement_point(point, name: str) -> np.ndarray:
    if not isinstance(point, MeasurementPoint):
        raise DistanceMeasurementError(
            f"{name} must be a MeasurementPoint, got {type(point).__name__}."
        )
    coordinate = np.array(point.coordinate, dtype=float)
    if coordinate.shape != (3,) or not np.all(np.isfinite(coordinate)):
        raise DistanceMeasurementError(
            f"{name} has an invalid (non-3-component or non-finite) coordinate: "
            f"{point.coordinate!r}."
        )
    return coordinate


def measure_point_to_point(
    point_a: MeasurementPoint, point_b: MeasurementPoint
) -> PointToPointMeasurement:
    """Euclidean distance, per-axis delta (b - a), and midpoint between
    two measurement endpoints.

    Never mutates ``point_a``/``point_b`` (both are frozen already) and
    never touches any point-cloud object -- it reads only the plain
    coordinate each ``MeasurementPoint`` already carries.

    Measuring a point against itself (same coordinate, same or
    different object) is valid and reports a distance of exactly 0.0;
    this is not treated as an error.

    Raises DistanceMeasurementError if either argument is not a
    MeasurementPoint with a finite 3-component coordinate.
    """
    coord_a = _require_measurement_point(point_a, "point_a")
    coord_b = _require_measurement_point(point_b, "point_b")

    delta = coord_b - coord_a
    distance = float(np.linalg.norm(delta))
    midpoint = (coord_a + coord_b) / 2.0

    return PointToPointMeasurement(
        point_a=point_a,
        point_b=point_b,
        distance=distance,
        delta=(float(delta[0]), float(delta[1]), float(delta[2])),
        midpoint=(float(midpoint[0]), float(midpoint[1]), float(midpoint[2])),
        coordinate_units="unverified",
    )
