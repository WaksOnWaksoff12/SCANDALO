"""Command-line interface for Virgin 2 point-cloud preprocessing.

Usage:
    python backend/cli_preprocess.py <scan_path>
        [--sample-points N [--sample-method uniform|poisson_disk]]
        [--voxel-size SIZE]
        [--nb-neighbors N --std-ratio RATIO]
        [--output PATH [--overwrite-output]]
        [--save-removed-outliers PATH]
        [--report PATH [--overwrite-report]]

A mesh input requires --sample-points (there is no point cloud to
preprocess otherwise). A point-cloud input ignores --sample-points
(sampling is mesh-only) and is used directly. Downsampling
(--voxel-size) and statistical outlier removal (--nb-neighbors +
--std-ratio) are each optional and run in that fixed order -- sample (if
needed) -> downsample -> remove outliers -- whichever stages you ask for.

Example:
    python backend/cli_preprocess.py "scans/original/JOHN RICK BARRACKS.obj" \\
        --sample-points 200000 --voxel-size 0.02 --nb-neighbors 16 --std-ratio 2.0 \\
        --output "scans/processed/barracks_cloud.ply" \\
        --report "scans/processed/barracks_preprocessing.json"

Exit codes: 0 success; 1 scan could not be loaded; 2 the JSON quality
report could not be written; 3 a preprocessing stage failed or the
stage/argument combination given doesn't make sense; 4 the processed
point cloud (or removed-outliers cloud) could not be written. argparse
itself exits 2 on bad arguments.

Per CLAUDE.md section 8 and this project's Virgin 2 scope: coordinate
units are never assumed, and a processed point cloud produced here is a
preprocessing intermediate, not validated measurement-grade geometry --
see preprocessing_report.py's standing notes, included in every report
this CLI writes.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from geometry.outlier_removal import OutlierRemovalError, remove_statistical_outliers
from geometry.point_cloud_downsampler import PointCloudDownsamplingError, downsample_point_cloud
from geometry.point_cloud_sampler import (
    POINT_CLOUD_INPUT_NOTE,
    PointCloudSamplingError,
    SamplingMethod,
    sample_mesh_to_point_cloud,
)
from geometry.point_cloud_writer import (
    PointCloudWriteError,
    is_inside_original_scans_dir,
    save_processed_point_cloud,
)
from geometry.preprocessing_report import (
    PreprocessingReportError,
    new_preprocessing_report,
    record_stage,
    write_preprocessing_report,
)
from geometry.scan_loader import GeometryType, ScanLoadError, load_scan

EXIT_OK = 0
EXIT_LOAD_ERROR = 1
EXIT_REPORT_ERROR = 2
EXIT_PREPROCESSING_ERROR = 3
EXIT_OUTPUT_WRITE_ERROR = 4


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli_preprocess.py",
        description=(
            "Preprocess a 3D scan into a cleaned point cloud: optional mesh "
            "sampling, then optional voxel downsampling, then optional "
            "statistical outlier removal. Each stage runs only if you pass "
            "its parameters."
        ),
    )
    parser.add_argument("scan_path", help="Path to the scan file to preprocess.")

    parser.add_argument(
        "--sample-points",
        type=int,
        metavar="N",
        help="Number of points to sample from a mesh input. Required if "
        "scan_path loads as a mesh; ignored for a point-cloud input.",
    )
    parser.add_argument(
        "--sample-method",
        choices=[SamplingMethod.UNIFORM.value, SamplingMethod.POISSON_DISK.value],
        default=SamplingMethod.UNIFORM.value,
        help="Mesh sampling method (default: uniform).",
    )

    parser.add_argument(
        "--voxel-size",
        type=float,
        metavar="SIZE",
        help="Voxel size for downsampling. Omit to skip downsampling.",
    )

    parser.add_argument(
        "--nb-neighbors",
        type=int,
        metavar="N",
        help="Neighbor count for statistical outlier removal. Must be "
        "given together with --std-ratio. Omit both to skip outlier removal.",
    )
    parser.add_argument(
        "--std-ratio",
        type=float,
        metavar="RATIO",
        help="Standard-deviation ratio for statistical outlier removal. "
        "Must be given together with --nb-neighbors.",
    )

    parser.add_argument(
        "--output",
        metavar="PATH",
        help="Write the final processed point cloud (.ply) to PATH.",
    )
    parser.add_argument(
        "--overwrite-output",
        action="store_true",
        help="Allow --output (and --save-removed-outliers) to overwrite an existing file.",
    )
    parser.add_argument(
        "--save-removed-outliers",
        metavar="PATH",
        help="Also write the points removed by outlier removal (.ply) to "
        "PATH, for audit. No-op if outlier removal did not run.",
    )

    parser.add_argument(
        "--report",
        metavar="PATH",
        help="Write a JSON preprocessing quality report to PATH.",
    )
    parser.add_argument(
        "--overwrite-report",
        action="store_true",
        help="Allow --report to overwrite an existing file at PATH.",
    )
    return parser


def format_summary(report) -> str:
    lines = [f"Source file: {report.source_path}", f"Coordinate units: {report.coordinate_units}"]
    for stage in report.stages:
        lines.append(f"\n[{stage.operation}]")
        lines.append(f"  parameters: {stage.parameters}")
        lines.append(f"  point count: {stage.point_count_before} -> {stage.point_count_after}")
        if stage.attribute_notes:
            lines.append(f"  attribute notes: {stage.attribute_notes}")
        for warning in stage.warnings:
            lines.append(f"  WARNING: {warning}")
    final_count = report.stages[-1].point_count_after if report.stages else None
    lines.append(f"\nFinal point count: {final_count}")
    lines.append("Notes:")
    for note in report.notes:
        lines.append(f"  - {note}")
    return "\n".join(lines)


def run(argv=None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if (args.nb_neighbors is None) != (args.std_ratio is None):
        print(
            "Error: --nb-neighbors and --std-ratio must be given together "
            "to run outlier removal.",
            file=sys.stderr,
        )
        return EXIT_PREPROCESSING_ERROR

    try:
        loaded = load_scan(args.scan_path)
    except ScanLoadError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_LOAD_ERROR

    report = new_preprocessing_report(args.scan_path)
    removed_outliers_cloud = None

    if loaded.geometry_type is GeometryType.MESH:
        if args.sample_points is None:
            print(
                "Error: scan_path loaded as a mesh; --sample-points is "
                "required to produce a point cloud to preprocess.",
                file=sys.stderr,
            )
            return EXIT_PREPROCESSING_ERROR
        try:
            sampling_result = sample_mesh_to_point_cloud(
                loaded.geometry, args.sample_points, method=args.sample_method
            )
        except PointCloudSamplingError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return EXIT_PREPROCESSING_ERROR

        report.add_stage(
            record_stage(
                f"sample_mesh_to_point_cloud ({sampling_result.method})",
                parameters={
                    "method": sampling_result.method,
                    "requested_points": sampling_result.requested_points,
                },
                geometry_before=loaded.geometry,
                geometry_after=sampling_result.point_cloud,
                attribute_notes={
                    "source_had_vertex_colors": sampling_result.source_had_vertex_colors,
                    "source_had_vertex_normals": sampling_result.source_had_vertex_normals,
                    "source_had_triangle_uvs": sampling_result.source_had_triangle_uvs,
                    "source_had_texture_image": sampling_result.source_had_texture_image,
                    "colors_carried_over": sampling_result.colors_carried_over,
                    "normals_carried_over": sampling_result.normals_carried_over,
                },
                warnings=sampling_result.warnings,
            )
        )
        current_cloud = sampling_result.point_cloud
    else:
        if args.sample_points is not None:
            print(f"Note: {POINT_CLOUD_INPUT_NOTE}", file=sys.stderr)
        current_cloud = loaded.geometry

    if args.voxel_size is not None:
        try:
            downsample_result = downsample_point_cloud(current_cloud, args.voxel_size)
        except PointCloudDownsamplingError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return EXIT_PREPROCESSING_ERROR

        report.add_stage(
            record_stage(
                "downsample_point_cloud",
                parameters={"voxel_size": downsample_result.voxel_size},
                geometry_before=current_cloud,
                geometry_after=downsample_result.point_cloud,
                attribute_notes={
                    "had_colors": downsample_result.had_colors,
                    "had_normals": downsample_result.had_normals,
                    "colors_preserved": downsample_result.colors_preserved,
                    "normals_preserved": downsample_result.normals_preserved,
                },
                warnings=downsample_result.warnings,
            )
        )
        current_cloud = downsample_result.point_cloud

    if args.nb_neighbors is not None:
        try:
            outlier_result = remove_statistical_outliers(
                current_cloud, args.nb_neighbors, args.std_ratio
            )
        except OutlierRemovalError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return EXIT_PREPROCESSING_ERROR

        report.add_stage(
            record_stage(
                "remove_statistical_outliers",
                parameters={
                    "nb_neighbors": outlier_result.nb_neighbors,
                    "std_ratio": outlier_result.std_ratio,
                },
                geometry_before=current_cloud,
                geometry_after=outlier_result.point_cloud,
                attribute_notes={
                    "removed_count": outlier_result.removed_count,
                    "removed_fraction": outlier_result.removed_fraction,
                },
                warnings=outlier_result.warnings,
            )
        )
        current_cloud = outlier_result.point_cloud
        removed_outliers_cloud = outlier_result.removed_point_cloud

    print(format_summary(report))

    if args.output:
        if is_inside_original_scans_dir(Path(args.output)):
            print(
                f"Error: refusing to write --output into an 'original' "
                f"scan directory: {args.output}",
                file=sys.stderr,
            )
            return EXIT_OUTPUT_WRITE_ERROR
        try:
            written = save_processed_point_cloud(
                current_cloud, args.output, args.scan_path, overwrite=args.overwrite_output
            )
        except PointCloudWriteError as exc:
            print(f"Error writing processed cloud: {exc}", file=sys.stderr)
            return EXIT_OUTPUT_WRITE_ERROR
        print(f"\nProcessed cloud written to: {written}")

    if args.save_removed_outliers:
        if removed_outliers_cloud is None:
            print(
                "Note: --save-removed-outliers given but outlier removal "
                "did not run (no --nb-neighbors/--std-ratio); nothing to save.",
                file=sys.stderr,
            )
        else:
            try:
                written = save_processed_point_cloud(
                    removed_outliers_cloud,
                    args.save_removed_outliers,
                    args.scan_path,
                    overwrite=args.overwrite_output,
                )
                print(f"Removed outlier points written to: {written}")
            except PointCloudWriteError as exc:
                print(f"Note: could not write removed-outliers cloud: {exc}", file=sys.stderr)

    if args.report:
        if is_inside_original_scans_dir(Path(args.report)):
            print(
                f"Error: refusing to write --report into an 'original' "
                f"scan directory: {args.report}",
                file=sys.stderr,
            )
            return EXIT_REPORT_ERROR
        try:
            written_report = write_preprocessing_report(
                report, args.report, args.scan_path, overwrite=args.overwrite_report
            )
        except PreprocessingReportError as exc:
            print(f"Error writing report: {exc}", file=sys.stderr)
            return EXIT_REPORT_ERROR
        print(f"Report written to: {written_report}")

    return EXIT_OK


def main(argv=None) -> None:
    sys.exit(run(argv))


if __name__ == "__main__":
    main()
