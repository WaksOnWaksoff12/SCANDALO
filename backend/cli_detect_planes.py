"""Command-line interface for Virgin 3 geometric surface detection.

Point-cloud inputs only -- preprocess an OBJ/mesh scan through
cli_preprocess.py (Virgin 2) first to get a .ply point cloud.

Usage:
    python backend/cli_detect_planes.py <scan_path>
        --distance-threshold SIZE --num-iterations N
        [--ransac-n N]
        [--max-planes N] [--min-inlier-count N] [--min-inlier-fraction F]
        [--min-remaining-points N]
        [--up-axis +x|-x|+y|-y|+z|-z|X,Y,Z]
        [--horizontal-angle-tolerance-deg DEG] [--vertical-angle-tolerance-deg DEG]
        [--position-near-extreme-fraction F] [--min-wall-vertical-extent-fraction F]
        [--report PATH [--overwrite-report]]
        [--save-planes-dir DIR] [--save-unassigned PATH] [--overwrite-output]
        [--visualize]

At least one of --max-planes, --min-inlier-count, --min-inlier-fraction is
required (detect_planes() itself refuses to run with no stopping rule).
--up-axis is optional; without it every plane stays unclassified (see
geometry/plane_classifier.py's module docstring -- CLAUDE.md forbids
assuming which axis is "up" in an unverified scan).

Example:
    python backend/cli_detect_planes.py "scans/processed/barracks_cloud.ply" \\
        --distance-threshold 0.02 --num-iterations 1000 --max-planes 6 \\
        --min-inlier-count 500 --up-axis +z \\
        --report "scans/processed/barracks_planes.json" --visualize

Exit codes: 0 success; 1 scan could not be loaded, or loaded as a mesh
(not supported here -- see cli_preprocess.py); 2 plane detection,
up-axis parsing, or classification failed; 3 the JSON report could not
be written; 4 a plane or unassigned-remainder cloud could not be
written. argparse itself exits 2 on bad arguments.

Per CLAUDE.md section 8: coordinate units are never assumed, a detected
plane is a candidate surface (not a verified physical component), and a
classification label is always a candidate -- see the standing notes
every written report carries (geometry/plane_detection_report.py).
"""

from __future__ import annotations

import argparse
import sys
from itertools import cycle
from pathlib import Path

import open3d as o3d

from geometry.multi_plane_detector import MultiPlaneDetectionError, detect_planes
from geometry.plane_classifier import (
    PlaneClassificationError,
    compute_scene_up_axis_range,
    describe_detected_planes,
    parse_up_axis,
)
from geometry.plane_detection_report import (
    PlaneDetectionReportError,
    new_plane_detection_report,
    write_plane_detection_report,
)
from geometry.point_cloud_writer import (
    PointCloudWriteError,
    is_inside_original_scans_dir,
    save_processed_point_cloud,
)
from geometry.scan_loader import GeometryType, ScanLoadError, load_scan

EXIT_OK = 0
EXIT_LOAD_ERROR = 1
EXIT_DETECTION_ERROR = 2
EXIT_REPORT_ERROR = 3
EXIT_OUTPUT_WRITE_ERROR = 4

_PLANE_COLOR_PALETTE = [
    (0.90, 0.10, 0.10),
    (0.10, 0.65, 0.10),
    (0.10, 0.40, 0.90),
    (0.95, 0.80, 0.10),
    (0.75, 0.10, 0.75),
    (0.10, 0.75, 0.75),
    (0.95, 0.50, 0.10),
    (0.55, 0.10, 0.85),
]
_UNASSIGNED_COLOR = (0.6, 0.6, 0.6)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli_detect_planes.py",
        description=(
            "Detect candidate planar surfaces in a point cloud via iterative "
            "RANSAC segmentation, optionally classify them (floor/ceiling/wall "
            "candidates) given an explicit up-axis, and report/visualize/save "
            "the results. Point-cloud inputs only."
        ),
    )
    parser.add_argument("scan_path", help="Path to a point-cloud scan file (e.g. a .ply).")

    parser.add_argument("--distance-threshold", type=float, required=True, metavar="SIZE")
    parser.add_argument("--num-iterations", type=int, default=1000, metavar="N")
    parser.add_argument("--ransac-n", type=int, default=3, metavar="N")

    parser.add_argument("--max-planes", type=int, metavar="N")
    parser.add_argument("--min-inlier-count", type=int, metavar="N")
    parser.add_argument("--min-inlier-fraction", type=float, metavar="F")
    parser.add_argument("--min-remaining-points", type=int, metavar="N")

    parser.add_argument(
        "--up-axis",
        metavar="AXIS",
        help="'+x'/'-x'/'+y'/'-y'/'+z'/'-z', or a raw vector 'X,Y,Z'. "
        "Omit to leave every plane unclassified.",
    )
    parser.add_argument("--horizontal-angle-tolerance-deg", type=float, metavar="DEG")
    parser.add_argument("--vertical-angle-tolerance-deg", type=float, metavar="DEG")
    parser.add_argument("--position-near-extreme-fraction", type=float, metavar="F")
    parser.add_argument("--min-wall-vertical-extent-fraction", type=float, metavar="F")

    parser.add_argument("--report", metavar="PATH")
    parser.add_argument("--overwrite-report", action="store_true")

    parser.add_argument(
        "--save-planes-dir",
        metavar="DIR",
        help="Write each detected plane's inlier cloud as plane_<index>.ply under DIR.",
    )
    parser.add_argument(
        "--save-unassigned",
        metavar="PATH",
        help="Write the final unassigned remainder cloud (.ply) to PATH.",
    )
    parser.add_argument("--overwrite-output", action="store_true")

    parser.add_argument("--visualize", action="store_true")
    return parser


def _parse_up_axis_arg(spec: str):
    if "," in spec:
        try:
            vector = tuple(float(part.strip()) for part in spec.split(","))
        except ValueError as exc:
            raise PlaneClassificationError(
                f"Could not parse up-axis vector '{spec}': {exc}"
            ) from exc
        return parse_up_axis(vector)
    return parse_up_axis(spec)


def build_colored_visualization_geometries(detection_result):
    """Copies of each plane's inlier cloud and the unassigned remainder,
    each painted a distinct flat color -- never mutates the result's own
    geometry objects. Unassigned points render in neutral gray."""
    geometries = []
    for plane, color in zip(detection_result.planes, cycle(_PLANE_COLOR_PALETTE)):
        colored = o3d.geometry.PointCloud(plane.inlier_cloud)
        colored.paint_uniform_color(color)
        geometries.append(colored)

    if len(detection_result.unassigned_cloud.points) > 0:
        unassigned_colored = o3d.geometry.PointCloud(detection_result.unassigned_cloud)
        unassigned_colored.paint_uniform_color(_UNASSIGNED_COLOR)
        geometries.append(unassigned_colored)

    return geometries


def format_summary(report) -> str:
    data = report.to_dict()
    lines = [
        f"Source file: {data['metadata']['source_path']}",
        f"Coordinate units: {data['metadata']['coordinate_units']}",
        f"Up axis: {data['metadata']['up_axis']}",
    ]
    for plane in data["planes"]:
        lines.append(f"\n[plane {plane['plane_index']}]")
        lines.append(f"  normal: {plane['normal']}")
        lines.append(f"  inliers: {plane['inlier_count']} "
                     f"({plane['inlier_fraction_of_original']:.2%} of original)")
        lines.append(f"  rms residual: {plane['rms_residual']:.6g}  "
                     f"max residual: {plane['max_abs_residual']:.6g}")
        lines.append(f"  classification: {plane['classification']}")
        for warning in plane["warnings"]:
            lines.append(f"  WARNING: {warning}")
    summary = data["summary"]
    lines.append(f"\nPlanes detected: {summary['plane_count']}")
    lines.append(f"Unassigned points: {summary['unassigned_point_count']} "
                 f"of {summary['original_point_count']}")
    lines.append(f"Stopping reason: {summary['stopping_reason']}")
    lines.append("Notes:")
    for note in data["notes"]:
        lines.append(f"  - {note}")
    return "\n".join(lines)


def run(argv=None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        loaded = load_scan(args.scan_path)
    except ScanLoadError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_LOAD_ERROR

    if loaded.geometry_type is not GeometryType.POINT_CLOUD:
        print(
            "Error: this CLI accepts point-cloud inputs only. "
            f"'{args.scan_path}' loaded as a mesh -- preprocess it with "
            "cli_preprocess.py first to produce a point cloud.",
            file=sys.stderr,
        )
        return EXIT_LOAD_ERROR

    cloud = loaded.geometry

    up_axis = None
    scene_up_axis_range = None
    if args.up_axis is not None:
        try:
            up_axis = _parse_up_axis_arg(args.up_axis)
            scene_up_axis_range = compute_scene_up_axis_range(cloud, up_axis)
        except PlaneClassificationError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return EXIT_DETECTION_ERROR

    try:
        detection_result = detect_planes(
            cloud,
            distance_threshold=args.distance_threshold,
            ransac_n=args.ransac_n,
            num_iterations=args.num_iterations,
            max_planes=args.max_planes,
            min_inlier_count=args.min_inlier_count,
            min_inlier_fraction=args.min_inlier_fraction,
            min_remaining_points=args.min_remaining_points,
        )
    except MultiPlaneDetectionError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_DETECTION_ERROR

    classification_kwargs = {}
    for name in (
        "horizontal_angle_tolerance_deg",
        "vertical_angle_tolerance_deg",
        "position_near_extreme_fraction",
        "min_wall_vertical_extent_fraction",
    ):
        value = getattr(args, name)
        if value is not None:
            classification_kwargs[name] = value

    try:
        descriptions = describe_detected_planes(
            detection_result.planes,
            up_axis=up_axis,
            scene_up_axis_range=scene_up_axis_range,
            **classification_kwargs,
        )
    except PlaneClassificationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_DETECTION_ERROR

    report = new_plane_detection_report(
        args.scan_path,
        detection_result,
        descriptions,
        up_axis_label=up_axis.label if up_axis is not None else None,
        scene_up_axis_range=scene_up_axis_range,
    )

    print(format_summary(report))

    if args.save_planes_dir:
        save_dir = Path(args.save_planes_dir)
        if is_inside_original_scans_dir(save_dir.resolve() if save_dir.exists() else save_dir):
            print(
                f"Error: refusing to write --save-planes-dir into an "
                f"'original' scan directory: {args.save_planes_dir}",
                file=sys.stderr,
            )
            return EXIT_OUTPUT_WRITE_ERROR
        for plane in detection_result.planes:
            destination = save_dir / f"plane_{plane.plane_index:02d}.ply"
            try:
                written = save_processed_point_cloud(
                    plane.inlier_cloud, destination, args.scan_path, overwrite=args.overwrite_output
                )
            except PointCloudWriteError as exc:
                print(f"Error writing plane {plane.plane_index}: {exc}", file=sys.stderr)
                return EXIT_OUTPUT_WRITE_ERROR
            print(f"Plane {plane.plane_index} written to: {written}")

    if args.save_unassigned:
        if len(detection_result.unassigned_cloud.points) == 0:
            print(
                "Note: --save-unassigned given but no points are unassigned; nothing to save.",
                file=sys.stderr,
            )
        else:
            try:
                written = save_processed_point_cloud(
                    detection_result.unassigned_cloud,
                    args.save_unassigned,
                    args.scan_path,
                    overwrite=args.overwrite_output,
                )
            except PointCloudWriteError as exc:
                print(f"Error writing unassigned remainder: {exc}", file=sys.stderr)
                return EXIT_OUTPUT_WRITE_ERROR
            print(f"Unassigned remainder written to: {written}")

    if args.report:
        if is_inside_original_scans_dir(Path(args.report)):
            print(
                f"Error: refusing to write --report into an 'original' "
                f"scan directory: {args.report}",
                file=sys.stderr,
            )
            return EXIT_REPORT_ERROR
        try:
            written_report = write_plane_detection_report(
                report, args.report, args.scan_path, overwrite=args.overwrite_report
            )
        except PlaneDetectionReportError as exc:
            print(f"Error writing report: {exc}", file=sys.stderr)
            return EXIT_REPORT_ERROR
        print(f"Report written to: {written_report}")

    if args.visualize:
        geometries = build_colored_visualization_geometries(detection_result)
        o3d.visualization.draw_geometries(
            geometries,
            window_name=f"SCANDALO - detected planes - {Path(args.scan_path).name}",
            width=1000,
            height=700,
        )

    return EXIT_OK


def main(argv=None) -> None:
    sys.exit(run(argv))


if __name__ == "__main__":
    main()
