"""Design-dimension records: structured facts from an engineering
drawing, kept entirely separate from any scan measurement.

Virgin 11, Checkpoint 4, part A. This module never computes anything
about a scan -- it only models and validates a human-supplied record of
what a drawing SAYS a component's dimension should be, with explicit
provenance (which drawing, which page/sheet) so a later report can
always be traced back to its source. Nothing here assumes a particular
building, drawing, or component -- there is no hardcoded project name
anywhere in this module (per the approved requirement).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from comparison.units import UnitError, is_supported_unit


class DesignDimensionError(Exception):
    """Raised when a design-dimension record fails validation."""


@dataclass(frozen=True)
class DesignDimension:
    dimension_id: str
    value: float
    unit: str
    component_reference: str
    source_drawing: str
    project_reference: Optional[str] = None
    source_page_or_sheet: Optional[str] = None
    source_annotation_reference: Optional[str] = None
    human_verified: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dimension_id": self.dimension_id,
            "value": self.value,
            "unit": self.unit,
            "component_reference": self.component_reference,
            "source_drawing": self.source_drawing,
            "project_reference": self.project_reference,
            "source_page_or_sheet": self.source_page_or_sheet,
            "source_annotation_reference": self.source_annotation_reference,
            "human_verified": self.human_verified,
            "metadata": dict(self.metadata),
        }


def _require_nonempty_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DesignDimensionError(f"{field_name!r} must be a non-empty string, got {value!r}.")
    return value


def new_design_dimension(
    dimension_id: str,
    value: float,
    unit: str,
    component_reference: str,
    source_drawing: str,
    project_reference: Optional[str] = None,
    source_page_or_sheet: Optional[str] = None,
    source_annotation_reference: Optional[str] = None,
    human_verified: bool = False,
    metadata: Optional[Dict[str, Any]] = None,
) -> DesignDimension:
    """Builds and validates a DesignDimension. Raises DesignDimensionError
    for any malformed field -- never silently coerces or drops a value.

    `unit` must be one of comparison.units.SUPPORTED_UNITS (an explicit,
    spelled-out length unit) -- this is the design value's OWN unit, as
    stated by the drawing; it is never assumed to be meters or anything
    else by default (CLAUDE.md section 8 / approved Checkpoint 4 scope).
    """
    dimension_id = _require_nonempty_str(dimension_id, "dimension_id")
    component_reference = _require_nonempty_str(component_reference, "component_reference")
    source_drawing = _require_nonempty_str(source_drawing, "source_drawing")

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DesignDimensionError(f"value must be numeric, got {value!r}.")
    value = float(value)
    if value < 0:
        raise DesignDimensionError(f"value must not be negative, got {value!r}.")

    if not is_supported_unit(unit):
        raise DesignDimensionError(str(UnitError(f"Unrecognized unit for design dimension: {unit!r}.")))

    if not isinstance(human_verified, bool):
        raise DesignDimensionError(f"human_verified must be a bool, got {human_verified!r}.")

    return DesignDimension(
        dimension_id=dimension_id,
        value=value,
        unit=unit,
        component_reference=component_reference,
        source_drawing=source_drawing,
        project_reference=project_reference,
        source_page_or_sheet=source_page_or_sheet,
        source_annotation_reference=source_annotation_reference,
        human_verified=human_verified,
        metadata=dict(metadata) if metadata else {},
    )


def design_dimension_from_dict(payload: Dict[str, Any]) -> DesignDimension:
    """The intake-facing constructor: builds a DesignDimension from a
    plain dict (one record of a loaded JSON/CSV file -- see intake.py),
    raising DesignDimensionError for a missing or malformed field rather
    than a raw KeyError/TypeError, so a malformed import file produces a
    readable per-record error.
    """
    if not isinstance(payload, dict):
        raise DesignDimensionError(f"Expected a dict for one design-dimension record, got {type(payload).__name__}.")
    try:
        return new_design_dimension(
            dimension_id=payload["dimension_id"],
            value=payload["value"],
            unit=payload["unit"],
            component_reference=payload["component_reference"],
            source_drawing=payload["source_drawing"],
            project_reference=payload.get("project_reference"),
            source_page_or_sheet=payload.get("source_page_or_sheet"),
            source_annotation_reference=payload.get("source_annotation_reference"),
            human_verified=bool(payload.get("human_verified", False)),
            metadata=payload.get("metadata"),
        )
    except KeyError as exc:
        raise DesignDimensionError(f"Design-dimension record is missing required field {exc}.") from exc
