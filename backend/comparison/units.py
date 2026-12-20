"""A small, explicit length-unit table and converter.

Deliberately tiny and deliberately NOT extensible by guessing: every
unit this module accepts is spelled out below, nothing is inferred from
a string's shape or prefix, and an unrecognized unit is always an error
(`UnitError`) rather than a silent pass-through or a best-effort parse.
This is a conscious scope boundary -- a general unit-parsing library is
not needed for a project whose actual problem is that most of its
numbers do not have a verified unit at all (see
docs/scandalo_no_db_sprint_handoff.md section 6's non-negotiable
requirements: "No default physical unit assumptions, ever").

This module only converts between SI/imperial LENGTH units that already
have an explicit, spelled-out unit string -- it has no opinion on
whether "unverified" scan coordinates may be treated as any of these
(that decision belongs to deviation_engine.py, which refuses to call
this module at all for an unverified scale).
"""

from __future__ import annotations

# Canonical base: meters. Every factor below is "how many meters is one
# of this unit" -- verified against standard SI/imperial definitions
# (1 inch = 0.0254 m exactly, 1 foot = 12 inches, by definition, not
# measured or approximated here).
_METERS_PER_UNIT = {
    "m": 1.0,
    "meter": 1.0,
    "meters": 1.0,
    "cm": 0.01,
    "centimeter": 0.01,
    "centimeters": 0.01,
    "mm": 0.001,
    "millimeter": 0.001,
    "millimeters": 0.001,
    "in": 0.0254,
    "inch": 0.0254,
    "inches": 0.0254,
    "ft": 0.3048,
    "foot": 0.3048,
    "feet": 0.3048,
}

SUPPORTED_UNITS = tuple(sorted(_METERS_PER_UNIT.keys()))


class UnitError(Exception):
    """Raised for an unrecognized unit string -- never silently ignored."""


def is_supported_unit(unit: str) -> bool:
    return isinstance(unit, str) and unit in _METERS_PER_UNIT


def convert(value: float, from_unit: str, to_unit: str) -> float:
    """Converts `value` from `from_unit` to `to_unit`. Raises UnitError
    for either an unrecognized unit -- never guesses, never falls back
    to treating an unknown unit as meters or as a no-op."""
    if not is_supported_unit(from_unit):
        raise UnitError(f"Unrecognized unit: {from_unit!r}. Supported units: {SUPPORTED_UNITS}.")
    if not is_supported_unit(to_unit):
        raise UnitError(f"Unrecognized unit: {to_unit!r}. Supported units: {SUPPORTED_UNITS}.")
    meters = value * _METERS_PER_UNIT[from_unit]
    return meters / _METERS_PER_UNIT[to_unit]
