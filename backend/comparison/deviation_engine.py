"""The deterministic design-vs-scan deviation engine.

Virgin 11, Checkpoint 4, part C. This is the only module that decides
PASS / FAIL / INDETERMINATE, and it is written to default to
INDETERMINATE whenever a precondition the approved scope calls out is
not met, rather than ever guess:

- Unverified scan units or scale -> INDETERMINATE.
- Unconfirmed feature association -> INDETERMINATE.
- Missing tolerance -> INDETERMINATE.
- Mismatched project/scan identity between the design dimension and its
  association -> INDETERMINATE.
- A tolerance boundary that measurement uncertainty straddles ->
  INDETERMINATE, never a forced PASS or FAIL.
- A zero design value never raises (no division by zero); only the
  percentage figure becomes unavailable (None), not the whole result.

Formulas (all computed in the design dimension's own unit):

    signed_deviation_mm     = scan_measured - design_value
    absolute_deviation_mm   = abs(signed_deviation_mm)
    percentage_deviation    = signed_deviation_mm / design_value * 100
                              (None when design_value == 0)
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional

from comparison.design_dimension import DesignDimension
from comparison.scan_measurement_association import ScanMeasurementAssociation
from comparison.units import UnitError, convert, is_supported_unit


class ComparisonOutcome(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    INDETERMINATE = "indeterminate"


class ToleranceError(Exception):
    """Raised when a Tolerance record itself is malformed."""


@dataclass(frozen=True)
class Tolerance:
    value: float
    unit: str

    def __post_init__(self) -> None:
        if isinstance(self.value, bool) or not isinstance(self.value, (int, float)):
            raise ToleranceError(f"Tolerance value must be numeric, got {self.value!r}.")
        if self.value < 0:
            raise ToleranceError(f"Tolerance value must not be negative, got {self.value!r}.")
        if not is_supported_unit(self.unit):
            raise ToleranceError(str(UnitError(f"Unrecognized tolerance unit: {self.unit!r}.")))

    def to_dict(self) -> Dict[str, Any]:
        return {"value": self.value, "unit": self.unit}


@dataclass(frozen=True)
class ComparisonResult:
    design_dimension_id: str
    association_id: str
    outcome: ComparisonOutcome
    reason: str
    design_value: float
    design_unit: str
    scan_measured_value: Optional[float]
    signed_deviation: Optional[float]
    absolute_deviation: Optional[float]
    percentage_deviation: Optional[float]
    tolerance: Optional[Tolerance]
    # Carried forward verbatim from the two input records (never
    # recomputed or guessed) so a standalone exported report -- read on
    # its own, without the original design-dimensions/associations files
    # open alongside it -- still answers "which drawing, which scan" for
    # every result, INDETERMINATE ones included. Audit finding, Virgin 11
    # review: a report that held only the two id strings forced a reader
    # to cross-reference a separate file by id to recover this; these
    # fields were added to close that gap without changing the shape of
    # anything the id strings already pointed to.
    component_reference: str = ""
    source_drawing: str = ""
    scan_id: str = ""
    source_report_reference: Optional[str] = None
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "design_dimension_id": self.design_dimension_id,
            "association_id": self.association_id,
            "outcome": self.outcome.value,
            "reason": self.reason,
            "design_value": self.design_value,
            "design_unit": self.design_unit,
            "scan_measured_value": self.scan_measured_value,
            "signed_deviation": self.signed_deviation,
            "absolute_deviation": self.absolute_deviation,
            "percentage_deviation": self.percentage_deviation,
            "tolerance": self.tolerance.to_dict() if self.tolerance is not None else None,
            "component_reference": self.component_reference,
            "source_drawing": self.source_drawing,
            "scan_id": self.scan_id,
            "source_report_reference": self.source_report_reference,
            "notes": self.notes,
        }


def _indeterminate(
    design_dimension: DesignDimension,
    association: ScanMeasurementAssociation,
    reason: str,
    tolerance: Optional[Tolerance] = None,
    scan_measured_value: Optional[float] = None,
) -> ComparisonResult:
    return ComparisonResult(
        design_dimension_id=design_dimension.dimension_id,
        association_id=association.association_id,
        outcome=ComparisonOutcome.INDETERMINATE,
        reason=reason,
        design_value=design_dimension.value,
        design_unit=design_dimension.unit,
        scan_measured_value=scan_measured_value,
        signed_deviation=None,
        absolute_deviation=None,
        percentage_deviation=None,
        tolerance=tolerance,
        component_reference=design_dimension.component_reference,
        source_drawing=design_dimension.source_drawing,
        scan_id=association.scan_id,
        source_report_reference=association.source_report_reference,
    )


def compare(
    design_dimension: DesignDimension,
    association: ScanMeasurementAssociation,
    tolerance: Optional[Tolerance],
) -> ComparisonResult:
    """Compares one design dimension against its associated scan
    measurement. Never raises for a data problem the approved scope
    anticipates -- it returns an INDETERMINATE ComparisonResult with a
    human-readable `reason` instead, so a whole batch of comparisons can
    always finish and a caller can always tell why one entry has no
    verdict.
    """
    if association.design_dimension_id != design_dimension.dimension_id:
        return _indeterminate(
            design_dimension,
            association,
            "Association does not reference this design dimension "
            f"(association points to {association.design_dimension_id!r}, "
            f"expected {design_dimension.dimension_id!r}).",
        )

    if (
        design_dimension.project_reference is not None
        and association.project_reference is not None
        and design_dimension.project_reference != association.project_reference
    ):
        return _indeterminate(
            design_dimension,
            association,
            "Mismatched project/scan identity: design dimension belongs to project "
            f"{design_dimension.project_reference!r}, association belongs to "
            f"{association.project_reference!r}.",
        )

    if not association.human_confirmed:
        return _indeterminate(
            design_dimension,
            association,
            "The scan measurement has not been human-confirmed as corresponding to this "
            "design dimension's component.",
        )

    if not association.is_scale_verified:
        return _indeterminate(
            design_dimension,
            association,
            "The scan's coordinate units/scale were never verified for this measurement "
            f"(scan_coordinate_units={association.scan_coordinate_units!r}); a raw scan "
            "distance in unverified units cannot be compared to a real-world design dimension.",
        )

    if tolerance is None:
        return _indeterminate(
            design_dimension,
            association,
            "No engineering tolerance was supplied for this comparison.",
        )

    scan_value_in_verified_unit = association.verified_distance()
    assert scan_value_in_verified_unit is not None  # guaranteed by is_scale_verified above
    verified_unit = association.verified_unit or association.scan_coordinate_units

    try:
        scan_value_in_design_unit = convert(scan_value_in_verified_unit, verified_unit, design_dimension.unit)
        tolerance_in_design_unit = convert(tolerance.value, tolerance.unit, design_dimension.unit)
        uncertainty_in_design_unit = (
            convert(association.measurement_uncertainty, verified_unit, design_dimension.unit)
            if association.measurement_uncertainty is not None
            else None
        )
    except UnitError as exc:
        return _indeterminate(
            design_dimension,
            association,
            f"Ambiguous or incompatible units for this comparison: {exc}",
        )

    signed_deviation = scan_value_in_design_unit - design_dimension.value
    absolute_deviation = abs(signed_deviation)
    percentage_deviation = (
        None if design_dimension.value == 0 else (signed_deviation / design_dimension.value) * 100.0
    )
    notes = ""
    if design_dimension.value == 0:
        notes = "Design value is zero; percentage deviation is not defined and was left unset."

    if uncertainty_in_design_unit is not None:
        lower_bound = absolute_deviation - uncertainty_in_design_unit
        upper_bound = absolute_deviation + uncertainty_in_design_unit
        if lower_bound <= tolerance_in_design_unit <= upper_bound:
            return ComparisonResult(
                design_dimension_id=design_dimension.dimension_id,
                association_id=association.association_id,
                outcome=ComparisonOutcome.INDETERMINATE,
                reason=(
                    "Measurement uncertainty overlaps the tolerance boundary: the deviation "
                    f"could be anywhere from {lower_bound:.6g} to {upper_bound:.6g} "
                    f"{design_dimension.unit}, straddling the tolerance of "
                    f"{tolerance_in_design_unit:.6g} {design_dimension.unit}."
                ),
                design_value=design_dimension.value,
                design_unit=design_dimension.unit,
                scan_measured_value=scan_value_in_design_unit,
                signed_deviation=signed_deviation,
                absolute_deviation=absolute_deviation,
                percentage_deviation=percentage_deviation,
                tolerance=tolerance,
                component_reference=design_dimension.component_reference,
                source_drawing=design_dimension.source_drawing,
                scan_id=association.scan_id,
                source_report_reference=association.source_report_reference,
                notes=notes,
            )

    outcome = ComparisonOutcome.PASS if absolute_deviation <= tolerance_in_design_unit else ComparisonOutcome.FAIL
    reason = (
        f"Absolute deviation {absolute_deviation:.6g} {design_dimension.unit} is "
        f"{'within' if outcome is ComparisonOutcome.PASS else 'outside'} the tolerance of "
        f"{tolerance_in_design_unit:.6g} {design_dimension.unit}."
    )

    return ComparisonResult(
        design_dimension_id=design_dimension.dimension_id,
        association_id=association.association_id,
        outcome=outcome,
        reason=reason,
        design_value=design_dimension.value,
        design_unit=design_dimension.unit,
        scan_measured_value=scan_value_in_design_unit,
        signed_deviation=signed_deviation,
        absolute_deviation=absolute_deviation,
        percentage_deviation=percentage_deviation,
        tolerance=tolerance,
        component_reference=design_dimension.component_reference,
        source_drawing=design_dimension.source_drawing,
        scan_id=association.scan_id,
        source_report_reference=association.source_report_reference,
        notes=notes,
    )
