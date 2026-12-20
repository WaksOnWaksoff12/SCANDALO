"""Conservative document-intake foundation: structured JSON/CSV import
only.

Virgin 11, Checkpoint 4, part D. Deliberately narrow: this module reads
only structured, already-digital records (JSON arrays of objects, or
CSV with a header row) that a human typed or exported themselves. There
is no speculative AI/OCR extraction here, and no PDF dimension
extraction -- the approved scope allows PDF intake only as safe
metadata, and this project's `requirements.txt` has no PDF-parsing
dependency installed. Rather than add one without the explicit
discussion CLAUDE.md section 9 requires, PDF support in this checkpoint
is limited to `PdfSourceReference`, a plain record of a PDF's filename
and a page/sheet a human already read and typed in -- never a parsed
byte of the PDF itself. Real PDF ingestion remains a future, separately
-approved step.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from comparison.design_dimension import DesignDimension, DesignDimensionError, design_dimension_from_dict
from comparison.scan_measurement_association import (
    ScanMeasurementAssociation,
    ScanMeasurementAssociationError,
    association_from_dict,
)


class IntakeError(Exception):
    """Raised for a malformed import file, with the record index that
    failed (when known) so a human can find and fix it quickly."""


@dataclass(frozen=True)
class PdfSourceReference:
    """A human-typed pointer into a PDF drawing set -- filename and
    page/sheet only. Never produced by opening or parsing a PDF file;
    see this module's docstring."""

    pdf_filename: str
    page_or_sheet: str
    note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"pdf_filename": self.pdf_filename, "page_or_sheet": self.page_or_sheet, "note": self.note}


def _load_json_records(path: Union[str, Path]) -> List[Dict[str, Any]]:
    path = Path(path)
    try:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
    except OSError as exc:
        raise IntakeError(f"Could not read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise IntakeError(f"{path} is not valid JSON: {exc}") from exc

    if not isinstance(payload, list):
        raise IntakeError(f"{path} must contain a JSON array of records, got {type(payload).__name__}.")
    return payload


def _coerce_bool(value: Any) -> Any:
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes"):
            return True
        if lowered in ("false", "0", "no", ""):
            return False
    return value


def _coerce_optional_float(value: Any) -> Any:
    if value is None or value == "":
        return None
    return _coerce_numeric_string(value)


def _coerce_numeric_string(value: Any) -> Any:
    """A CSV cell is always a string; a required numeric field like
    `value` or `scan_distance` needs converting before it reaches the
    dataclass constructor, which only accepts int/float. A string that
    does not parse as a float is returned unchanged, so the constructor
    still raises its own readable "must be numeric" error rather than
    this function silently swallowing a genuinely malformed value."""
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return value
    return value


def _load_csv_records(path: Union[str, Path]) -> List[Dict[str, Any]]:
    path = Path(path)
    try:
        with open(path, "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
    except OSError as exc:
        raise IntakeError(f"Could not read {path}: {exc}") from exc

    records: List[Dict[str, Any]] = []
    for row in rows:
        record: Dict[str, Any] = {}
        for key, raw_value in row.items():
            value: Any = raw_value if raw_value != "" else None
            if key == "metadata" and value:
                try:
                    value = json.loads(value)
                except json.JSONDecodeError as exc:
                    raise IntakeError(f"{path}: metadata column is not valid JSON: {exc}") from exc
            record[key] = value
        records.append(record)
    return records


def load_design_dimensions(path: Union[str, Path]) -> List[DesignDimension]:
    """Loads design-dimension records from a .json or .csv file. Raises
    IntakeError naming the file and the failing record's index for any
    malformed row -- the whole file is rejected rather than silently
    skipping a bad record."""
    path = Path(path)
    if path.suffix.lower() == ".json":
        raw_records = _load_json_records(path)
    elif path.suffix.lower() == ".csv":
        raw_records = _load_csv_records(path)
    else:
        raise IntakeError(f"Unsupported design-dimension import format: {path.suffix!r} (use .json or .csv).")

    dimensions: List[DesignDimension] = []
    for index, raw in enumerate(raw_records):
        record = dict(raw)
        if "human_verified" in record:
            record["human_verified"] = _coerce_bool(record["human_verified"])
        if "value" in record:
            record["value"] = _coerce_numeric_string(record["value"])
        try:
            dimensions.append(design_dimension_from_dict(record))
        except DesignDimensionError as exc:
            raise IntakeError(f"{path} record {index}: {exc}") from exc
    return dimensions


def load_scan_measurement_associations(path: Union[str, Path]) -> List[ScanMeasurementAssociation]:
    """Loads scan-measurement association records from a .json or .csv
    file, with the same per-record error reporting as
    load_design_dimensions."""
    path = Path(path)
    if path.suffix.lower() == ".json":
        raw_records = _load_json_records(path)
    elif path.suffix.lower() == ".csv":
        raw_records = _load_csv_records(path)
    else:
        raise IntakeError(f"Unsupported association import format: {path.suffix!r} (use .json or .csv).")

    associations: List[ScanMeasurementAssociation] = []
    for index, raw in enumerate(raw_records):
        record = dict(raw)
        if "human_confirmed" in record:
            record["human_confirmed"] = _coerce_bool(record["human_confirmed"])
        if "scan_distance" in record:
            record["scan_distance"] = _coerce_numeric_string(record["scan_distance"])
        for numeric_field in ("verified_scale_to_unit", "measurement_uncertainty"):
            if numeric_field in record:
                record[numeric_field] = _coerce_optional_float(record[numeric_field])
        try:
            associations.append(association_from_dict(record))
        except ScanMeasurementAssociationError as exc:
            raise IntakeError(f"{path} record {index}: {exc}") from exc
    return associations
