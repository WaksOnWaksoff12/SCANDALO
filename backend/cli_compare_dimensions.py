"""Command-line interface for Virgin 11 dimensional comparison.

Usage:
    python backend/cli_compare_dimensions.py <design_dimensions_path> <associations_path>
        [--tolerances PATH]
        [--report-json PATH] [--report-csv PATH] [--overwrite-report]

Loads design-dimension records (comparison.design_dimension, from a
JSON array or a CSV file) and scan-measurement association records
(comparison.scan_measurement_association, same formats), matches each
association to its design dimension by `design_dimension_id`, and
computes a deterministic PASS/FAIL/INDETERMINATE comparison
(comparison.deviation_engine.compare) for every association.

--tolerances is optional: a JSON object mapping a design_dimension_id to
{"value": <number>, "unit": <unit string>}. A dimension with no entry
there gets no tolerance, which the deviation engine always reports as
INDETERMINATE ("no engineering tolerance was supplied") -- never a
guessed or invented tolerance.

This CLI never measures anything from a point cloud, never invents a
design dimension or a scan association, and never assumes a scan's
coordinate units -- all of that must already be present, explicitly, in
the input files (see the approved Checkpoint 4 scope).

Exit codes: 0 success; 1 an input file could not be loaded/parsed; 2 a
report could not be written. argparse itself exits 2 on bad arguments.

Example:
    python backend/cli_compare_dimensions.py \\
        datasets/comparisons/example_dimensions.json \\
        datasets/comparisons/example_associations.json \\
        --tolerances datasets/comparisons/example_tolerances.json \\
        --report-json datasets/comparisons/example_report.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, Optional

from comparison.comparison_report import (
    ComparisonReportError,
    build_report,
    write_comparison_report_csv,
    write_comparison_report_json,
)
from comparison.deviation_engine import Tolerance, ToleranceError, compare
from comparison.intake import IntakeError, load_design_dimensions, load_scan_measurement_associations

EXIT_OK = 0
EXIT_LOAD_ERROR = 1
EXIT_REPORT_ERROR = 2


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli_compare_dimensions.py",
        description=(
            "Compare design-dimension records against human-confirmed, backend-measured scan "
            "distances and report a deterministic PASS/FAIL/INDETERMINATE outcome for each."
        ),
    )
    parser.add_argument("design_dimensions_path", help="Path to a design-dimensions .json or .csv file.")
    parser.add_argument("associations_path", help="Path to a scan-measurement-associations .json or .csv file.")
    parser.add_argument(
        "--tolerances",
        metavar="PATH",
        default=None,
        help='JSON object mapping design_dimension_id -> {"value": N, "unit": "mm"}. '
        "A dimension with no entry here is always reported INDETERMINATE.",
    )
    parser.add_argument("--report-json", metavar="PATH", help="Write a JSON comparison report to PATH.")
    parser.add_argument("--report-csv", metavar="PATH", help="Write a CSV comparison report to PATH.")
    parser.add_argument(
        "--overwrite-report", action="store_true", help="Allow --report-json/--report-csv to overwrite an existing file."
    )
    return parser


def _load_tolerances(path: Optional[str]) -> Dict[str, Tolerance]:
    if path is None:
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except OSError as exc:
        raise IntakeError(f"Could not read tolerances file {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise IntakeError(f"{path} is not valid JSON: {exc}") from exc

    if not isinstance(raw, dict):
        raise IntakeError(f"{path} must contain a JSON object mapping dimension id to tolerance, got {type(raw).__name__}.")

    tolerances: Dict[str, Tolerance] = {}
    for dimension_id, entry in raw.items():
        if not isinstance(entry, dict) or "value" not in entry or "unit" not in entry:
            raise IntakeError(f"{path}: tolerance entry for {dimension_id!r} must be an object with 'value' and 'unit'.")
        try:
            tolerances[dimension_id] = Tolerance(value=entry["value"], unit=entry["unit"])
        except ToleranceError as exc:
            raise IntakeError(f"{path}: invalid tolerance for {dimension_id!r}: {exc}") from exc
    return tolerances


def format_summary(report) -> str:
    counts = report.summary_counts
    lines = [
        f"Comparisons: {len(report.results)} "
        f"(pass={counts['pass']}, fail={counts['fail']}, indeterminate={counts['indeterminate']})",
        "",
    ]
    for result in report.results:
        lines.append(
            f"  [{result.outcome.value.upper()}] {result.design_dimension_id} <- {result.association_id}: {result.reason}"
        )
    return "\n".join(lines)


def run(argv=None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        design_dimensions = load_design_dimensions(args.design_dimensions_path)
        associations = load_scan_measurement_associations(args.associations_path)
        tolerances = _load_tolerances(args.tolerances)
    except IntakeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_LOAD_ERROR

    dimensions_by_id = {d.dimension_id: d for d in design_dimensions}

    results = []
    for association in associations:
        design_dimension = dimensions_by_id.get(association.design_dimension_id)
        if design_dimension is None:
            print(
                f"Error: association {association.association_id!r} references unknown "
                f"design_dimension_id {association.design_dimension_id!r}.",
                file=sys.stderr,
            )
            return EXIT_LOAD_ERROR
        tolerance = tolerances.get(association.design_dimension_id)
        results.append(compare(design_dimension, association, tolerance))

    report = build_report(results)
    print(format_summary(report))

    if args.report_json:
        try:
            written = write_comparison_report_json(report, args.report_json, overwrite=args.overwrite_report)
        except ComparisonReportError as exc:
            print(f"Error writing JSON report: {exc}", file=sys.stderr)
            return EXIT_REPORT_ERROR
        print(f"\nJSON report written to: {written}")

    if args.report_csv:
        try:
            written = write_comparison_report_csv(report, args.report_csv, overwrite=args.overwrite_report)
        except ComparisonReportError as exc:
            print(f"Error writing CSV report: {exc}", file=sys.stderr)
            return EXIT_REPORT_ERROR
        print(f"\nCSV report written to: {written}")

    return EXIT_OK


def main(argv=None) -> None:
    sys.exit(run(argv))


if __name__ == "__main__":
    main()
