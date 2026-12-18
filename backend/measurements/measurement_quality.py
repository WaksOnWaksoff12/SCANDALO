"""Measurement quality and provenance annotation.

Virgin 4, Stage 4D. Builds a structured note describing one
``PointToPointMeasurement`` (Stage 4B), given each endpoint's
``MeasurementPoint`` provenance (Stage 4A) and, where a snap occurred,
the ``PlaneCorrespondence`` it was snapped against (Stage 4C).

Per the approved correction: a snapped endpoint's plane RMS/max residual
is recorded here ONLY as a plane-FIT quality indicator -- how well that
plane's own RANSAC inliers sit on its fitted equation. It is never
described as, computed into, or substituted for a calibrated
measurement-uncertainty bound, because no scale calibration against a
physical reference exists anywhere in this project. This module
therefore never emits a numeric error bound (e.g. "+/- 2mm") for the
measured distance.

Five things are always kept separate, never blended into one "accuracy"
figure:

1. The numerical distance computation itself (exact arithmetic on the
   given coordinates -- not a source of error in itself).
2. Scan sampling/reconstruction limitations (point clouds are sampled
   approximations of the original mesh; see Virgin 2).
3. Each endpoint's own provenance, and, if snapped, its snap mode,
   displacement, and the relevant plane's fit-quality indicators.
4. Unverified coordinate units (CLAUDE.md section 8).
5. The explicit absence of any accuracy validation against a physical
   reference -- stated unconditionally, every time.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from measurements.distance_measurement import PointToPointMeasurement
from measurements.measurement_point import EndpointProvenance, MeasurementPoint
from measurements.plane_snapping import PlaneCorrespondence

SAMPLING_LIMITATION_NOTE = (
    "This measurement is taken on a point cloud, which is a sampled "
    "approximation of the original scanned surface (see Virgin 2's "
    "sampling/downsampling/outlier-removal pipeline). A distance between "
    "two points in a sampled cloud is not identical to the true distance "
    "on the original continuous mesh surface; voxel downsampling in "
    "particular can shift a point by up to roughly half the chosen voxel "
    "size from its true nearest surface location."
)

COORDINATE_UNITS_UNVERIFIED_NOTE = (
    "Coordinate units are unverified. This distance is a raw geometric "
    "number in the scan's own coordinate space -- do not assume meters, "
    "centimeters, or millimeters."
)

NO_ACCURACY_VALIDATION_NOTE = (
    "No scale calibration or physical reference measurement exists for "
    "this scan. This measurement has NOT been validated against any "
    "physical ground truth. No centimeter- or millimeter-level accuracy "
    "claim is made or implied, for this measurement or any other value "
    "in this report."
)

PLANE_FIT_QUALITY_ONLY_NOTE = (
    "A snapped endpoint's plane rms_residual/max_abs_residual describe "
    "how well that plane's own RANSAC inliers sit on its fitted "
    "equation -- a plane FIT quality indicator only. They are NOT a "
    "calibrated measurement-uncertainty bound for the distance reported "
    "here and must never be read as one."
)

DEFAULT_PROJECTION_SUPPORT_WARNING_FRACTION = 0.10


class MeasurementQualityError(Exception):
    """Raised when a measurement-quality report cannot be safely built."""


@dataclass(frozen=True)
class EndpointQualityNote:
    source_label: str
    provenance: str
    nearest_observed_distance: Optional[float]
    snap_mode: Optional[str] = None
    plane_index: Optional[int] = None
    snap_displacement: Optional[float] = None
    plane_fit_rms_residual: Optional[float] = None
    plane_fit_max_abs_residual: Optional[float] = None
    plane_fit_inlier_fraction_of_original: Optional[float] = None
    plane_fit_classification: Optional[str] = None
    plane_footprint_diagonal: Optional[float] = None


@dataclass(frozen=True)
class MeasurementQualityReport:
    distance: float
    coordinate_units: str
    endpoint_a: EndpointQualityNote
    endpoint_b: EndpointQualityNote
    warnings: Tuple[str, ...]
    sampling_limitation_note: str = SAMPLING_LIMITATION_NOTE
    coordinate_units_note: str = COORDINATE_UNITS_UNVERIFIED_NOTE
    accuracy_validation_note: str = NO_ACCURACY_VALIDATION_NOTE
    plane_fit_quality_only_note: str = PLANE_FIT_QUALITY_ONLY_NOTE


def _endpoint_quality_note(
    point: MeasurementPoint, correspondence: Optional[PlaneCorrespondence]
) -> EndpointQualityNote:
    if not isinstance(point, MeasurementPoint):
        raise MeasurementQualityError(f"Expected a MeasurementPoint, got {type(point).__name__}.")

    snap_mode = point.details.get("snap_mode")
    plane_index = point.details.get("plane_index")
    snap_displacement = point.details.get("snap_displacement")

    plane_fit_rms = plane_fit_max = plane_fit_fraction = plane_fit_class = None
    plane_footprint_diagonal = None

    if correspondence is not None:
        if not isinstance(correspondence, PlaneCorrespondence):
            raise MeasurementQualityError(
                f"Expected a PlaneCorrespondence, got {type(correspondence).__name__}."
            )
        if snap_mode is None:
            raise MeasurementQualityError(
                f"A plane correspondence was given for endpoint '{point.source_label}', "
                "but that endpoint was not snapped to a plane (no snap_mode in its details)."
            )
        if correspondence.plane_index != plane_index:
            raise MeasurementQualityError(
                f"Plane correspondence plane_index ({correspondence.plane_index}) does not "
                f"match the endpoint's own recorded plane_index ({plane_index})."
            )
        plane_fit_rms = correspondence.reported_rms_residual
        plane_fit_max = correspondence.reported_max_abs_residual
        plane_fit_fraction = correspondence.reported_inlier_fraction_of_original
        plane_fit_class = correspondence.reported_classification
        plane_footprint_diagonal = correspondence.plane_footprint_diagonal
    elif snap_mode is not None:
        raise MeasurementQualityError(
            f"Endpoint '{point.source_label}' was snapped to plane {plane_index} "
            "(snap_mode present in its details) but no matching PlaneCorrespondence "
            "was supplied -- cannot report plane-fit quality for it."
        )

    return EndpointQualityNote(
        source_label=point.source_label,
        provenance=point.provenance.value,
        nearest_observed_distance=point.nearest_observed_distance,
        snap_mode=snap_mode,
        plane_index=plane_index,
        snap_displacement=snap_displacement,
        plane_fit_rms_residual=plane_fit_rms,
        plane_fit_max_abs_residual=plane_fit_max,
        plane_fit_inlier_fraction_of_original=plane_fit_fraction,
        plane_fit_classification=plane_fit_class,
        plane_footprint_diagonal=plane_footprint_diagonal,
    )


def _generate_warnings(
    measurement: PointToPointMeasurement,
    note_a: EndpointQualityNote,
    note_b: EndpointQualityNote,
) -> Tuple[str, ...]:
    warnings = []

    # Fixed after a safety review: a snapped endpoint's source_label is kept
    # IDENTICAL to its scan's original source_label by the caller (see
    # cli_measure.py) -- a successful snap has already been validated by
    # verify_plane_correspondence() to belong to that same scan, so the two
    # endpoints genuinely share a source whenever this check matters. This
    # comparison now only fires for an actual source mismatch (e.g. two
    # endpoints deliberately built from two different cloud files), not as a
    # side effect of one endpoint having been snapped.
    if note_a.source_label != note_b.source_label:
        warnings.append(
            f"Endpoints come from different sources ('{note_a.source_label}' vs "
            f"'{note_b.source_label}') -- confirm they share the same coordinate "
            "frame before interpreting this distance."
        )

    for note in (note_a, note_b):
        if (
            note.provenance == EndpointProvenance.USER_COORDINATE.value
            and note.snap_mode is None
            and note.nearest_observed_distance is not None
            and note.nearest_observed_distance > 0
        ):
            warnings.append(
                f"Endpoint '{note.source_label}' is a user-supplied coordinate, "
                f"{note.nearest_observed_distance:.6g} (unverified units) from the "
                "nearest real observed point -- it may not lie on the scanned surface."
            )

        if (
            note.snap_mode == "projected"
            and note.nearest_observed_distance is not None
            and note.plane_footprint_diagonal is not None
            and note.plane_footprint_diagonal > 0
        ):
            support_fraction = note.nearest_observed_distance / note.plane_footprint_diagonal
            if support_fraction > DEFAULT_PROJECTION_SUPPORT_WARNING_FRACTION:
                warnings.append(
                    f"Endpoint '{note.source_label}' is a projected point whose "
                    f"nearest real observed point on plane {note.plane_index} is "
                    f"{note.nearest_observed_distance:.6g} away "
                    f"({support_fraction:.0%} of that plane's own observed "
                    "footprint) -- it lacks nearby observed support and should be "
                    "treated as an extrapolation beyond the plane's actual scanned "
                    "extent, not an interpolation within it."
                )

    if measurement.distance == 0.0:
        warnings.append(
            "Measured distance is exactly zero -- both endpoints resolve to the "
            "same coordinate."
        )

    return tuple(warnings)


def build_measurement_quality_report(
    measurement: PointToPointMeasurement,
    plane_correspondence_a: Optional[PlaneCorrespondence] = None,
    plane_correspondence_b: Optional[PlaneCorrespondence] = None,
) -> MeasurementQualityReport:
    """Build a MeasurementQualityReport for ``measurement``.

    ``plane_correspondence_a``/``plane_correspondence_b`` must be given
    if (and only if) the matching endpoint was snapped to a plane (its
    ``details`` contains a ``snap_mode``) -- supplying one for an
    unsnapped endpoint, omitting one for a snapped endpoint, or supplying
    one whose ``plane_index`` does not match the endpoint's own recorded
    ``plane_index`` all raise MeasurementQualityError, rather than
    silently guessing which plane it refers to.
    """
    if not isinstance(measurement, PointToPointMeasurement):
        raise MeasurementQualityError(
            f"Expected a PointToPointMeasurement, got {type(measurement).__name__}."
        )

    note_a = _endpoint_quality_note(measurement.point_a, plane_correspondence_a)
    note_b = _endpoint_quality_note(measurement.point_b, plane_correspondence_b)
    warnings = _generate_warnings(measurement, note_a, note_b)

    return MeasurementQualityReport(
        distance=measurement.distance,
        coordinate_units=measurement.coordinate_units,
        endpoint_a=note_a,
        endpoint_b=note_b,
        warnings=warnings,
    )


def _endpoint_note_to_dict(note: EndpointQualityNote) -> Dict[str, Any]:
    plane_fit_quality = None
    if note.plane_fit_rms_residual is not None:
        plane_fit_quality = {
            "rms_residual": note.plane_fit_rms_residual,
            "max_abs_residual": note.plane_fit_max_abs_residual,
            "inlier_fraction_of_original": note.plane_fit_inlier_fraction_of_original,
            "classification": note.plane_fit_classification,
            "plane_footprint_diagonal": note.plane_footprint_diagonal,
        }
    return {
        "source_label": note.source_label,
        "provenance": note.provenance,
        "nearest_observed_distance": note.nearest_observed_distance,
        "snap_mode": note.snap_mode,
        "plane_index": note.plane_index,
        "snap_displacement": note.snap_displacement,
        "plane_fit_quality": plane_fit_quality,
    }


def measurement_quality_report_to_dict(report: MeasurementQualityReport) -> Dict[str, Any]:
    if not isinstance(report, MeasurementQualityReport):
        raise MeasurementQualityError(
            f"Expected a MeasurementQualityReport, got {type(report).__name__}."
        )
    return {
        "distance": report.distance,
        "coordinate_units": report.coordinate_units,
        "endpoint_a": _endpoint_note_to_dict(report.endpoint_a),
        "endpoint_b": _endpoint_note_to_dict(report.endpoint_b),
        "warnings": list(report.warnings),
        "notes": {
            "sampling_limitation": report.sampling_limitation_note,
            "coordinate_units": report.coordinate_units_note,
            "accuracy_validation": report.accuracy_validation_note,
            "plane_fit_quality_only": report.plane_fit_quality_only_note,
        },
    }
