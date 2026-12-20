"""Scan-measurement associations: links one DesignDimension to one real,
backend-confirmed distance measurement, with everything the deviation
engine needs to refuse to guess.

Virgin 11, Checkpoint 4, part B. An association never computes or
re-measures anything -- `scan_distance` here is copied verbatim from a
`measurements.distance_measurement.DistanceMeasurement` /
`measurement_report.MeasurementReport` that `measurements/` already
produced. This module's only job is to require, explicitly, the facts
the project's own standing rules say may never be assumed:

- WHICH scan this came from (`scan_id`) and which project it belongs to
  (`project_reference`), so a later comparison can refuse a mismatch
  rather than silently compare across unrelated structures.
- That a human (not an algorithm) confirmed the scan measurement really
  corresponds to the design dimension's component (`human_confirmed`) --
  mirrors Virgin 1-6's own provenance discipline (never claim more
  certainty than was actually checked).
- That the scan's coordinate units were verified for THIS measurement,
  and what they resolve to in a comparison-ready unit
  (`verified_unit` + `verified_scale_to_unit`), BOTH left `None` by
  default. A `DistanceMeasurement`'s own `coordinate_units` field is
  today always the literal string `"unverified"` (see
  measurements/distance_measurement.py) -- this module never treats
  that as meters, millimeters, or any other unit. Only an explicit,
  separately-supplied verification (e.g. a human measuring a known
  calibration reference in the same scan) may set these two fields.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from comparison.units import UnitError, is_supported_unit

UNVERIFIED_SCAN_UNITS = "unverified"


class ScanMeasurementAssociationError(Exception):
    """Raised when an association record fails validation."""


@dataclass(frozen=True)
class ScanMeasurementAssociation:
    association_id: str
    design_dimension_id: str
    scan_id: str
    project_reference: Optional[str]
    scan_distance: float
    scan_coordinate_units: str
    human_confirmed: bool
    verified_unit: Optional[str] = None
    verified_scale_to_unit: Optional[float] = None
    measurement_uncertainty: Optional[float] = None
    source_report_reference: Optional[str] = None
    notes: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_scale_verified(self) -> bool:
        """True only when a human has supplied BOTH the target unit and
        the scale factor needed to reach it -- never true just because
        the scan happens to carry real-looking numbers."""
        return (
            self.scan_coordinate_units != UNVERIFIED_SCAN_UNITS
            or (self.verified_unit is not None and self.verified_scale_to_unit is not None)
        )

    def verified_distance(self) -> Optional[float]:
        """The scan distance converted to `verified_unit`, or None if
        the scale was never verified. Never falls back to assuming the
        raw number is already in `verified_unit`."""
        if not self.is_scale_verified:
            return None
        if self.verified_scale_to_unit is not None:
            return self.scan_distance * self.verified_scale_to_unit
        # scan_coordinate_units is itself a real, named unit (not the
        # "unverified" sentinel) and no separate scale was supplied --
        # the raw number is already expressed in that named unit.
        return self.scan_distance

    def to_dict(self) -> Dict[str, Any]:
        return {
            "association_id": self.association_id,
            "design_dimension_id": self.design_dimension_id,
            "scan_id": self.scan_id,
            "project_reference": self.project_reference,
            "scan_distance": self.scan_distance,
            "scan_coordinate_units": self.scan_coordinate_units,
            "human_confirmed": self.human_confirmed,
            "verified_unit": self.verified_unit,
            "verified_scale_to_unit": self.verified_scale_to_unit,
            "measurement_uncertainty": self.measurement_uncertainty,
            "source_report_reference": self.source_report_reference,
            "notes": self.notes,
            "metadata": dict(self.metadata),
        }


def _require_nonempty_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ScanMeasurementAssociationError(f"{field_name!r} must be a non-empty string, got {value!r}.")
    return value


def _require_optional_positive_float(value: Any, field_name: str) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ScanMeasurementAssociationError(f"{field_name} must be numeric or None, got {value!r}.")
    value = float(value)
    if value < 0:
        raise ScanMeasurementAssociationError(f"{field_name} must not be negative, got {value!r}.")
    return value


def new_scan_measurement_association(
    association_id: str,
    design_dimension_id: str,
    scan_id: str,
    scan_distance: float,
    human_confirmed: bool,
    project_reference: Optional[str] = None,
    scan_coordinate_units: str = UNVERIFIED_SCAN_UNITS,
    verified_unit: Optional[str] = None,
    verified_scale_to_unit: Optional[float] = None,
    measurement_uncertainty: Optional[float] = None,
    source_report_reference: Optional[str] = None,
    notes: str = "",
    metadata: Optional[Dict[str, Any]] = None,
) -> ScanMeasurementAssociation:
    """Builds and validates a ScanMeasurementAssociation. Raises
    ScanMeasurementAssociationError for any malformed field.

    Passing `verified_unit`/`verified_scale_to_unit` is a deliberate,
    separate claim that a human has verified this specific scan's scale
    for this specific measurement -- it is never inferred from
    `scan_coordinate_units` or any other field.
    """
    association_id = _require_nonempty_str(association_id, "association_id")
    design_dimension_id = _require_nonempty_str(design_dimension_id, "design_dimension_id")
    scan_id = _require_nonempty_str(scan_id, "scan_id")
    scan_coordinate_units = _require_nonempty_str(scan_coordinate_units, "scan_coordinate_units")

    if isinstance(scan_distance, bool) or not isinstance(scan_distance, (int, float)):
        raise ScanMeasurementAssociationError(f"scan_distance must be numeric, got {scan_distance!r}.")
    scan_distance = float(scan_distance)
    if scan_distance < 0:
        raise ScanMeasurementAssociationError(f"scan_distance must not be negative, got {scan_distance!r}.")

    if not isinstance(human_confirmed, bool):
        raise ScanMeasurementAssociationError(f"human_confirmed must be a bool, got {human_confirmed!r}.")

    if verified_unit is not None:
        if not is_supported_unit(verified_unit):
            raise ScanMeasurementAssociationError(
                str(UnitError(f"Unrecognized verified_unit: {verified_unit!r}."))
            )
        if verified_scale_to_unit is None:
            raise ScanMeasurementAssociationError(
                "verified_unit was supplied without verified_scale_to_unit -- a verified unit alone "
                "does not say how to convert the raw scan distance into it."
            )

    verified_scale_to_unit = _require_optional_positive_float(verified_scale_to_unit, "verified_scale_to_unit")
    measurement_uncertainty = _require_optional_positive_float(measurement_uncertainty, "measurement_uncertainty")

    if scan_coordinate_units != UNVERIFIED_SCAN_UNITS and not is_supported_unit(scan_coordinate_units):
        raise ScanMeasurementAssociationError(
            str(UnitError(
                f"Unrecognized scan_coordinate_units: {scan_coordinate_units!r}. Use "
                f"{UNVERIFIED_SCAN_UNITS!r} unless the scan's own units are a verified, named length unit."
            ))
        )

    return ScanMeasurementAssociation(
        association_id=association_id,
        design_dimension_id=design_dimension_id,
        scan_id=scan_id,
        project_reference=project_reference,
        scan_distance=scan_distance,
        scan_coordinate_units=scan_coordinate_units,
        human_confirmed=human_confirmed,
        verified_unit=verified_unit,
        verified_scale_to_unit=verified_scale_to_unit,
        measurement_uncertainty=measurement_uncertainty,
        source_report_reference=source_report_reference,
        notes=notes,
        metadata=dict(metadata) if metadata else {},
    )


def association_from_dict(payload: Dict[str, Any]) -> ScanMeasurementAssociation:
    """Intake-facing constructor mirroring design_dimension_from_dict:
    readable per-record errors instead of a raw KeyError/TypeError."""
    if not isinstance(payload, dict):
        raise ScanMeasurementAssociationError(
            f"Expected a dict for one association record, got {type(payload).__name__}."
        )
    try:
        return new_scan_measurement_association(
            association_id=payload["association_id"],
            design_dimension_id=payload["design_dimension_id"],
            scan_id=payload["scan_id"],
            scan_distance=payload["scan_distance"],
            human_confirmed=bool(payload.get("human_confirmed", False)),
            project_reference=payload.get("project_reference"),
            scan_coordinate_units=payload.get("scan_coordinate_units", UNVERIFIED_SCAN_UNITS),
            verified_unit=payload.get("verified_unit"),
            verified_scale_to_unit=payload.get("verified_scale_to_unit"),
            measurement_uncertainty=payload.get("measurement_uncertainty"),
            source_report_reference=payload.get("source_report_reference"),
            notes=payload.get("notes", ""),
            metadata=payload.get("metadata"),
        )
    except KeyError as exc:
        raise ScanMeasurementAssociationError(f"Association record is missing required field {exc}.") from exc
