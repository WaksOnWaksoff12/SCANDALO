"""Command-line interface for Virgin 7 dataset validation.

Usage:
    python backend/cli_validate_dataset.py <manifest_path> --classes PATH
        [--dataset-root PATH]
        [--split-ratios TRAIN,VAL,TEST] [--split-seed N]
        [--session-metadata PATH]... [--strict-structure-evaluation]
        [--report PATH [--overwrite-report]]

Loads a dataset manifest (JSON, see ai.dataset_manifest) and a class
list (one class name per line), checks every referenced image/label
file actually exists, flags duplicate images and malformed/out-of-range
annotations, summarizes sessions, and plans a leakage-safe train/val/test
split by whole session -- never by shuffled individual image (see
ai.dataset_split's module docstring for why).

Repeat --session-metadata once per known session_meta.json
(ai.session_tracking.SessionMetadata) to enable structure-level
splitting: sessions sharing a known structure_id are kept in the same
split, closing the leakage gap plain session-level splitting cannot
close on its own. Omit it entirely to keep the original session-level-
only behavior unchanged. Add --strict-structure-evaluation to fail
instead of warn when a session's structure identity is unknown. Either
way, the composed dataset readiness status (ai.dataset_readiness) is
always printed and, with --report, written into the JSON report.

This CLI never trains a model, never downloads anything, and never
invents a label. Per the project owner's explicit Virgin 7 scope:
PyTorch/Ultralytics are not installed and are not imported anywhere in
this module or the ai.* package it uses.

Exit codes: 0 success; 1 the manifest, class list, split ratios, or
session metadata could not be loaded/parsed (including conflicting or,
under --strict-structure-evaluation, unknown structure identity); 2 the
report could not be written. argparse itself exits 2 on bad arguments.

Example:
    python backend/cli_validate_dataset.py datasets/manifests/barracks.json \\
        --classes datasets/classes.example.txt \\
        --report datasets/manifests/barracks_validation_report.json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ai.annotation_validation import validate_annotations
from ai.dataset_manifest import DatasetManifestError, load_manifest, validate_manifest
from ai.dataset_readiness import assess_dataset_readiness
from ai.dataset_report import DatasetReportError, new_dataset_report, write_dataset_report
from ai.dataset_split import DatasetSplitError, plan_leakage_safe_split
from ai.session_tracking import (
    SessionMetadataError,
    build_structure_map,
    load_session_metadata,
    summarize_sessions,
)

EXIT_OK = 0
EXIT_LOAD_ERROR = 1
EXIT_REPORT_ERROR = 2


class ClassListError(Exception):
    """Raised when the --classes file cannot be read or is empty."""


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli_validate_dataset.py",
        description=(
            "Validate a YOLO-style dataset manifest's structure and "
            "annotations, summarize sessions, and plan a leakage-safe "
            "train/val/test split. Does not train a model."
        ),
    )
    parser.add_argument("manifest_path", help="Path to a dataset manifest JSON file.")
    parser.add_argument(
        "--classes",
        required=True,
        metavar="PATH",
        help="Path to a text file listing one class name per line.",
    )
    parser.add_argument(
        "--dataset-root",
        metavar="PATH",
        default=None,
        help="Root directory image_path/label_path entries are relative to. "
        "Defaults to the manifest file's own parent directory.",
    )
    parser.add_argument(
        "--split-ratios",
        metavar="TRAIN,VAL,TEST",
        default="0.7,0.15,0.15",
        help="Comma-separated train/val/test ratios, must sum to 1.0 (default: 0.7,0.15,0.15).",
    )
    parser.add_argument(
        "--split-seed",
        type=int,
        default=0,
        help="Seed for deterministic split shuffling (default: 0).",
    )
    parser.add_argument(
        "--session-metadata",
        metavar="PATH",
        action="append",
        default=None,
        help="Path to a session_meta.json file (ai.session_tracking.SessionMetadata). "
        "Repeat this flag once per session to supply known structure_id values, "
        "enabling structure-level (not just session-level) leakage-safe splitting. "
        "Omit entirely to keep today's session-level-only split behavior unchanged.",
    )
    parser.add_argument(
        "--strict-structure-evaluation",
        action="store_true",
        help="Require every session to have a known structure_id (from --session-metadata) "
        "before planning a split; fail instead of silently treating an unknown structure "
        "identity as its own independent structure. Has no effect without --session-metadata.",
    )
    parser.add_argument("--report", metavar="PATH", help="Write a JSON validation report to PATH.")
    parser.add_argument(
        "--overwrite-report", action="store_true", help="Allow --report to overwrite an existing file."
    )
    return parser


def _load_class_names(path: str) -> list:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ClassListError(f"Could not read class list file {path}: {exc}") from exc
    names = [line.strip() for line in text.splitlines() if line.strip()]
    if not names:
        raise ClassListError(f"Class list file is empty: {path}")
    return names


def format_summary(manifest_result, annotation_result, session_summaries, split_plan, readiness=None) -> str:
    lines = [
        f"Images in manifest: {manifest_result.image_count}",
        f"Sessions: {', '.join(manifest_result.session_ids) or '(none)'}",
    ]
    if manifest_result.missing_image_files:
        lines.append(f"  MISSING image files: {len(manifest_result.missing_image_files)}")
    if manifest_result.missing_label_files:
        lines.append(f"  MISSING label files: {len(manifest_result.missing_label_files)}")
    if manifest_result.duplicate_image_paths:
        lines.append(f"  DUPLICATE image_path entries: {manifest_result.duplicate_image_paths}")
    if manifest_result.duplicate_image_content:
        lines.append(
            f"  DUPLICATE image content (by hash): {len(manifest_result.duplicate_image_content)} group(s)"
        )
    if manifest_result.images_without_label_path:
        lines.append(f"  Images with no recorded label_path: {len(manifest_result.images_without_label_path)}")

    lines.append(
        f"\nAnnotation check: {len(annotation_result.file_results)} label file(s), "
        f"{annotation_result.total_boxes} total box(es), "
        f"{annotation_result.empty_label_file_count} empty (background) file(s)"
    )
    for file_result in annotation_result.file_results:
        if not file_result.is_clean:
            lines.append(f"  ISSUE in {file_result.label_path}: {file_result.to_dict()}")

    lines.append("\nSession summary:")
    for s in session_summaries:
        lines.append(
            f"  {s.session_id}: {s.image_count} image(s), "
            f"{s.images_with_label_path} labeled, {s.images_without_label_path} unlabeled"
        )

    lines.append(f"\nSplit plan (seed={split_plan.seed}, ratios={split_plan.ratios}):")
    for split_name, count in split_plan.session_counts.items():
        lines.append(f"  {split_name}: {count} session(s)")
    for warning in split_plan.warnings:
        lines.append(f"  WARNING: {warning}")

    if readiness is not None:
        lines.append(f"\nDataset readiness: {readiness.status}")
        for reason in readiness.blocking_reasons:
            lines.append(f"  BLOCKING: {reason}")
        for note in readiness.advisory_notes:
            lines.append(f"  NOTE: {note}")

    return "\n".join(lines)


def run(argv=None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        manifest = load_manifest(args.manifest_path)
        class_names = _load_class_names(args.classes)
    except (DatasetManifestError, ClassListError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_LOAD_ERROR

    dataset_root = args.dataset_root or str(Path(args.manifest_path).resolve().parent)

    try:
        manifest_result = validate_manifest(manifest, dataset_root)
    except DatasetManifestError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_LOAD_ERROR

    annotation_result = validate_annotations(manifest, class_names, dataset_root)
    session_summaries = summarize_sessions(manifest)

    session_metadata = None
    structure_map = None
    if args.session_metadata:
        loaded_metadata = []
        for path in args.session_metadata:
            try:
                loaded_metadata.append(load_session_metadata(path))
            except SessionMetadataError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return EXIT_LOAD_ERROR
        try:
            # Pass every loaded record, duplicates included: build_structure_map
            # must see every record for a session_id to catch two files
            # disagreeing about that session's structure_id. Deduplicating by
            # session_id first (keeping only the last file loaded) would hide
            # exactly that conflict instead of raising on it.
            structure_map = build_structure_map(loaded_metadata)
        except SessionMetadataError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return EXIT_LOAD_ERROR
        session_metadata = {meta.session_id: meta for meta in loaded_metadata}

    try:
        ratios = tuple(float(x) for x in args.split_ratios.split(","))
        if len(ratios) != 3:
            raise DatasetSplitError(f"--split-ratios must have exactly 3 comma-separated values, got {ratios}.")
        split_plan = plan_leakage_safe_split(
            manifest_result.session_ids,
            ratios=ratios,
            seed=args.split_seed,
            structure_map=structure_map,
            strict_evaluation=args.strict_structure_evaluation,
        )
    except (ValueError, DatasetSplitError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_LOAD_ERROR

    readiness = assess_dataset_readiness(
        manifest_result, annotation_result, session_metadata=session_metadata, split_plan=split_plan
    )

    print(format_summary(manifest_result, annotation_result, session_summaries, split_plan, readiness))

    if args.report:
        report = new_dataset_report(args.manifest_path, dataset_root, class_names)
        report.manifest_result = manifest_result
        report.annotation_result = annotation_result
        report.session_summaries = list(session_summaries)
        report.split_plan = split_plan
        report.readiness = readiness
        try:
            written = write_dataset_report(report, args.report, overwrite=args.overwrite_report)
        except DatasetReportError as exc:
            print(f"Error writing report: {exc}", file=sys.stderr)
            return EXIT_REPORT_ERROR
        print(f"\nReport written to: {written}")

    return EXIT_OK


def main(argv=None) -> None:
    sys.exit(run(argv))


if __name__ == "__main__":
    main()
