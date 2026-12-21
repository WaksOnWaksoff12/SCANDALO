"""JSON/CSV reporting for a batch of dimensional comparisons.

Virgin 11, Checkpoint 4, part E. A report is just the serialized form of
the ComparisonResult list deviation_engine.compare() already produced --
this module adds no new computation, only formatting and file I/O, with
the same overwrite-protection convention as
backend/ai/dataset_report.py's write_dataset_report.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Union

from comparison.deviation_engine import ComparisonResult

CSV_FIELDNAMES = [
    "design_dimension_id",
    "association_id",
    "outcome",
    "reason",
    "design_value",
    "design_unit",
    "scan_measured_value",
    "signed_deviation",
    "absolute_deviation",
    "percentage_deviation",
    "tolerance_value",
    "tolerance_unit",
    "component_reference",
    "source_drawing",
    "scan_id",
    "source_report_reference",
    "notes",
]


class ComparisonReportError(Exception):
    """Raised when a comparison report cannot be built or written."""


@dataclass(frozen=True)
class ComparisonBatchReport:
    results: List[ComparisonResult] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def summary_counts(self) -> Dict[str, int]:
        counts = {"pass": 0, "fail": 0, "indeterminate": 0}
        for result in self.results:
            counts[result.outcome.value] += 1
        return counts

    def to_dict(self) -> Dict[str, Any]:
        return {
            "metadata": dict(self.metadata),
            "summary": self.summary_counts,
            "results": [r.to_dict() for r in self.results],
        }

    def to_csv_rows(self) -> List[Dict[str, Any]]:
        rows = []
        for r in self.results:
            row = r.to_dict()
            tolerance = row.pop("tolerance")
            row["tolerance_value"] = tolerance["value"] if tolerance else None
            row["tolerance_unit"] = tolerance["unit"] if tolerance else None
            rows.append({name: row.get(name) for name in CSV_FIELDNAMES})
        return rows


def build_report(results: List[ComparisonResult], metadata: Dict[str, Any] = None) -> ComparisonBatchReport:
    return ComparisonBatchReport(results=list(results), metadata=dict(metadata) if metadata else {})


def _check_destination(destination: Path, overwrite: bool) -> None:
    if destination.exists() and destination.is_dir():
        raise ComparisonReportError(f"Destination is a directory, not a file: {destination}")
    if destination.exists() and not overwrite:
        raise ComparisonReportError(
            f"Comparison report already exists at {destination}. Pass overwrite=True to replace it."
        )


def write_comparison_report_json(
    report: ComparisonBatchReport, destination: Union[str, Path], overwrite: bool = False
) -> Path:
    destination = Path(destination)
    _check_destination(destination, overwrite)
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with open(destination, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2)
    except OSError as exc:
        raise ComparisonReportError(f"Could not write comparison report to {destination}: {exc}") from exc
    return destination


def write_comparison_report_csv(
    report: ComparisonBatchReport, destination: Union[str, Path], overwrite: bool = False
) -> Path:
    destination = Path(destination)
    _check_destination(destination, overwrite)
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with open(destination, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDNAMES)
            writer.writeheader()
            for row in report.to_csv_rows():
                writer.writerow(row)
    except OSError as exc:
        raise ComparisonReportError(f"Could not write comparison report to {destination}: {exc}") from exc
    return destination
