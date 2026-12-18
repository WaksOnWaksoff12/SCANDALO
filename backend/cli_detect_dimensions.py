"""Command-line interface for Virgin 6 automatic dimension-candidate detection.

Consumes a Virgin 3 plane-detection JSON report AND the real saved
``plane_<NN>.ply`` inlier clouds it was generated from (written by
``cli_detect_planes.py --save-planes-dir``) -- never the JSON report
alone, for the same reason ``measurements/plane_snapping.py`` requires
the real plane cloud for manual snapping: the report stores no per-point
data, so plane membership cannot be safely reconstructed from it. Every
plane entry in the report is cross-checked against its real saved cloud
via ``measurements.plane_snapping.verify_plane_correspondence`` (the
exact function ``cli_measure.py`` already uses for a single manual
snap) before any pair geometry is computed; a mismatched or missing
plane cloud REJECTS the whole run, not just that one plane.

Usage:
    python backend/cli_detect_dimensions.py <scan_path>
        --planes-report PATH --planes-dir DIR
        [--angle-tolerance-deg DEG] [--min-overlap-fraction F]
        [--min-support-fraction F] [--min-separation-multiplier F]
        [--endpoint-support-warning-fraction F]
        [--endpoint-support-rejection-fraction F]
        [--report PATH [--overwrite-report]]
        [--visualize]

Example (matching the approved initial real-scan experimental
parameters):
    python backend/cli_detect_dimensions.py "scans/processed/barracks_cloud.ply" \\
        --planes-report "scans/processed/barracks_planes.json" \\
        --planes-dir "scans/processed/barracks_planes" \\
        --angle-tolerance-deg 5 --min-overlap-fraction 0.20 \\
        --min-support-fraction 0.03 --min-separation-multiplier 5 \\
        --report "scans/processed/barracks_dimension_candidates.json" --visualize

Exit codes: 0 success; 1 the scan, plane report, or a plane cloud could
not be loaded; 2 a plane cloud failed its correspondence check against
the plane report (rejected, not merely warned about); 3 dimension-
candidate detection itself failed (bad parameter, or an internal
geometry-consistency failure); 4 the JSON report could not be written.
argparse itself exits 2 on bad arguments.

Per the approved Virgin 6 architecture: every threshold below is
explicit and caller-configurable (CLAUDE.md section 8 -- no RANSAC- or
geometry-adjacent parameter is presented as silently "correct" for an
unknown scan); the written report's own `parameters` field always
records exactly what was used. A dimension candidate here is a
FITTED-PLANE SEPARATION between two independently verified planes, never
a validated physical dimension and never a wall/room/building
measurement -- see every candidate's standing notes
(geometry/dimension_candidate_report.py).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import open3d as o3d

from geometry.dimension_candidate_report import (
    DimensionCandidateReportError,
    compute_consumed_artifact_hashes,
    new_dimension_candidate_report,
    write_dimension_candidate_report,
)
from geometry.dimension_candidates import (
    DEFAULT_ANGLE_TOLERANCE_DEG,
    DEFAULT_ENDPOINT_SUPPORT_REJECTION_FRACTION,
    DEFAULT_ENDPOINT_SUPPORT_WARNING_FRACTION,
    DEFAULT_MIN_OVERLAP_FRACTION,
    DEFAULT_MIN_SEPARATION_MULTIPLIER,
    DEFAULT_MIN_SUPPORT_FRACTION,
    DimensionCandidateError,
    find_dimension_candidates,
)
from geometry.point_cloud_writer import is_inside_original_scans_dir
from geometry.scan_loader import GeometryType, ScanLoadError, load_scan
from measurements.plane_snapping import PlaneSnapError, verify_plane_correspondence

EXIT_OK = 0
EXIT_LOAD_ERROR = 1
EXIT_CORRESPONDENCE_ERROR = 2
EXIT_DETECTION_ERROR = 3
EXIT_REPORT_ERROR = 4

_UNHIGHLIGHTED_PLANE_COLOR = (0.55, 0.58, 0.62)
# Deliberately NOT cli_measure.py's manual-measurement palette (red/blue
# markers, yellow segment) -- an automatic candidate must look visually
# distinct from a manual measurement (approved Virgin 6 requirement E).
_CANDIDATE_ENDPOINT_COLOR = (0.15, 0.85, 0.45)
_CANDIDATE_SEGMENT_COLOR = (0.15, 0.70, 0.85)
_SPHERE_RADIUS_FRACTION_OF_DIAGONAL = 0.01
_CYLINDER_RADIUS_FRACTION_OF_DIAGONAL = 0.004
_MIN_RADIUS = 1e-6


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli_detect_dimensions.py",
        description=(
            "Detect automatic dimension candidates from pairs of Virgin 3 "
            "detected planes (parallel, overlapping, well-separated, well-"
            "supported), with explicit rejection reasons for every pair that "
            "does not qualify. Requires the plane-detection JSON report AND "
            "the real saved plane_<NN>.ply inlier clouds it was generated from."
        ),
    )
    parser.add_argument("scan_path", help="Path to the point-cloud scan plane detection was run on.")
    parser.add_argument("--planes-report", required=True, metavar="PATH")
    parser.add_argument("--planes-dir", required=True, metavar="DIR")

    parser.add_argument("--angle-tolerance-deg", type=float, default=DEFAULT_ANGLE_TOLERANCE_DEG, metavar="DEG")
    parser.add_argument(
        "--min-overlap-fraction", type=float, default=DEFAULT_MIN_OVERLAP_FRACTION, metavar="F"
    )
    parser.add_argument(
        "--min-support-fraction", type=float, default=DEFAULT_MIN_SUPPORT_FRACTION, metavar="F"
    )
    parser.add_argument(
        "--min-separation-multiplier",
        type=float,
        default=DEFAULT_MIN_SEPARATION_MULTIPLIER,
        metavar="F",
    )
    parser.add_argument(
        "--endpoint-support-warning-fraction",
        type=float,
        default=DEFAULT_ENDPOINT_SUPPORT_WARNING_FRACTION,
        metavar="F",
    )
    parser.add_argument(
        "--endpoint-support-rejection-fraction",
        type=float,
        default=DEFAULT_ENDPOINT_SUPPORT_REJECTION_FRACTION,
        metavar="F",
    )

    parser.add_argument("--report", metavar="PATH")
    parser.add_argument("--overwrite-report", action="store_true")

    parser.add_argument("--visualize", action="store_true")
    return parser


def _load_plane_report(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _load_verified_planes(scan_path: str, plane_report: dict, planes_dir: Path):
    """Loads and verifies every plane entry in `plane_report`. Returns
    (correspondences, clouds_by_index, cloud_paths_by_index). Raises
    ScanLoadError if a plane cloud file is missing or unreadable;
    PlaneSnapError if any plane fails its correspondence check (the
    whole run is rejected, not just that one plane)."""
    try:
        plane_entries = plane_report["planes"]
    except (KeyError, TypeError) as exc:
        raise ScanLoadError(
            f"'{planes_dir.parent}' report has no 'planes' list; not a valid "
            "plane-detection report."
        ) from exc

    correspondences = []
    clouds_by_index = {}
    cloud_paths_by_index = {}
    for entry in plane_entries:
        plane_index = entry["plane_index"]
        cloud_path = planes_dir / f"plane_{plane_index:02d}.ply"
        if not cloud_path.exists():
            raise ScanLoadError(
                f"Plane {plane_index} has no saved cloud at expected path "
                f"'{cloud_path}'. Re-run cli_detect_planes.py with "
                "--save-planes-dir to produce it."
            )
        plane_cloud = o3d.io.read_point_cloud(str(cloud_path))
        if not plane_cloud.has_points():
            raise ScanLoadError(f"Plane cloud file has no points: {cloud_path}")

        correspondence = verify_plane_correspondence(
            plane_cloud, plane_report, plane_index, scan_path
        )
        correspondences.append(correspondence)
        clouds_by_index[plane_index] = plane_cloud
        cloud_paths_by_index[plane_index] = cloud_path

    return correspondences, clouds_by_index, cloud_paths_by_index


def format_summary(report) -> str:
    data = report.to_dict()
    lines = [
        f"Source scan: {data['metadata']['source_scan_path']}",
        f"Plane-detection report: {data['metadata']['plane_detection_report_path']}",
        f"Planes directory: {data['metadata']['planes_dir']}",
        f"Coordinate units: {data['metadata']['coordinate_units']}",
        f"Generated at: {data['metadata']['generated_at']}",
        f"Plane-report hash: {data['metadata']['artifact_hashes']['plane_report_sha256'][:16]}...",
        "",
        "Parameters:",
    ]
    for key, value in data["parameters"].items():
        lines.append(f"  {key}: {value}")

    lines.append("")
    lines.append(f"Accepted dimension candidates: {data['summary']['candidate_count']}")
    for candidate in data["candidates"]:
        lines.append(
            f"\n[plane {candidate['plane_index_a']} <-> plane {candidate['plane_index_b']}]"
        )
        lines.append(f"  fitted_plane_separation: {candidate['fitted_plane_separation']:.6g}")
        lines.append(f"  parallel_angle_deg: {candidate['parallel_angle_deg']:.3f}")
        lines.append(f"  overlap_fraction: {candidate['overlap_fraction']:.2%}")
        lines.append(
            f"  support: {candidate['support_fraction_a']:.2%} / {candidate['support_fraction_b']:.2%}"
        )
        lines.append(
            f"  rms_residual: {candidate['rms_residual_a']:.6g} / {candidate['rms_residual_b']:.6g}"
        )
        lines.append(f"  classification: {candidate['classification_a']} / {candidate['classification_b']}")
        for warning in candidate["warnings"]:
            lines.append(f"  WARNING: {warning}")

    lines.append(f"\nRejected plane pairs: {data['summary']['rejected_pair_count']}")
    for rejected in data["rejected_pairs"]:
        lines.append(f"  [plane {rejected['plane_index_a']} <-> plane {rejected['plane_index_b']}]")
        for reason in rejected["reasons"]:
            lines.append(f"    - {reason}")

    lines.append("")
    lines.append("Notes:")
    for note in data["notes"]:
        lines.append(f"  - {note}")
    return "\n".join(lines)


def build_visualization_geometries(clouds_by_index: dict, report) -> list:
    """Copies only -- never mutates any plane cloud. Every plane renders
    in a neutral color; each accepted candidate draws two small spheres
    at its constructed endpoints and a connecting cylinder, in a palette
    deliberately distinct from cli_measure.py's manual-measurement
    colors (approved Virgin 6 requirement: automatic candidates must be
    visually distinguishable from the manual ruler)."""
    geometries = []
    all_points = []
    for cloud in clouds_by_index.values():
        colored = o3d.geometry.PointCloud(cloud)
        colored.paint_uniform_color(_UNHIGHLIGHTED_PLANE_COLOR)
        geometries.append(colored)
        all_points.append(np.asarray(cloud.points))

    if all_points:
        stacked = np.concatenate(all_points, axis=0)
        diagonal = float(np.linalg.norm(stacked.max(axis=0) - stacked.min(axis=0)))
    else:
        diagonal = 1.0

    sphere_radius = max(diagonal * _SPHERE_RADIUS_FRACTION_OF_DIAGONAL, _MIN_RADIUS)
    cylinder_radius = max(diagonal * _CYLINDER_RADIUS_FRACTION_OF_DIAGONAL, _MIN_RADIUS)

    for candidate in report.candidates:
        coord_a = np.array(candidate.endpoint_a.coordinate)
        coord_b = np.array(candidate.endpoint_b.coordinate)

        sphere_a = o3d.geometry.TriangleMesh.create_sphere(radius=sphere_radius)
        sphere_a.translate(coord_a)
        sphere_a.paint_uniform_color(_CANDIDATE_ENDPOINT_COLOR)
        sphere_a.compute_vertex_normals()
        geometries.append(sphere_a)

        sphere_b = o3d.geometry.TriangleMesh.create_sphere(radius=sphere_radius)
        sphere_b.translate(coord_b)
        sphere_b.paint_uniform_color(_CANDIDATE_ENDPOINT_COLOR)
        sphere_b.compute_vertex_normals()
        geometries.append(sphere_b)

        segment_vector = coord_b - coord_a
        length = float(np.linalg.norm(segment_vector))
        if length > 1e-9:
            direction = segment_vector / length
            cylinder = o3d.geometry.TriangleMesh.create_cylinder(radius=cylinder_radius, height=length)
            z_axis = np.array([0.0, 0.0, 1.0])
            cos_angle = float(np.clip(np.dot(z_axis, direction), -1.0, 1.0))
            if cos_angle < -1.0 + 1e-12:
                rotation = np.diag([1.0, -1.0, -1.0])
            elif cos_angle > 1.0 - 1e-12:
                rotation = np.eye(3)
            else:
                axis = np.cross(z_axis, direction)
                axis = axis / np.linalg.norm(axis)
                angle = np.arccos(cos_angle)
                k_matrix = np.array(
                    [[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]]
                )
                rotation = (
                    np.eye(3) + np.sin(angle) * k_matrix + (1 - np.cos(angle)) * (k_matrix @ k_matrix)
                )
            cylinder.rotate(rotation, center=(0.0, 0.0, 0.0))
            cylinder.translate((coord_a + coord_b) / 2.0)
            cylinder.paint_uniform_color(_CANDIDATE_SEGMENT_COLOR)
            cylinder.compute_vertex_normals()
            geometries.append(cylinder)

    return geometries


def run(argv=None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    planes_dir = Path(args.planes_dir)

    try:
        loaded = load_scan(args.scan_path)
    except ScanLoadError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_LOAD_ERROR
    if loaded.geometry_type is not GeometryType.POINT_CLOUD:
        print(
            "Error: this CLI accepts point-cloud inputs only. "
            f"'{args.scan_path}' loaded as a mesh.",
            file=sys.stderr,
        )
        return EXIT_LOAD_ERROR

    try:
        plane_report = _load_plane_report(args.planes_report)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Error: could not read plane-detection report '{args.planes_report}': {exc}", file=sys.stderr)
        return EXIT_LOAD_ERROR

    try:
        correspondences, clouds_by_index, cloud_paths_by_index = _load_verified_planes(
            args.scan_path, plane_report, planes_dir
        )
    except ScanLoadError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_LOAD_ERROR
    except PlaneSnapError as exc:
        print(f"Error: plane correspondence check failed -- rejecting the run: {exc}", file=sys.stderr)
        return EXIT_CORRESPONDENCE_ERROR

    try:
        distance_threshold = plane_report["parameters"]["distance_threshold"]
    except (KeyError, TypeError) as exc:
        print(
            f"Error: plane-detection report is missing parameters.distance_threshold: {exc}",
            file=sys.stderr,
        )
        return EXIT_LOAD_ERROR

    try:
        detection_result = find_dimension_candidates(
            correspondences,
            clouds_by_index,
            distance_threshold=distance_threshold,
            angle_tolerance_deg=args.angle_tolerance_deg,
            min_overlap_fraction=args.min_overlap_fraction,
            min_support_fraction=args.min_support_fraction,
            min_separation_multiplier=args.min_separation_multiplier,
            endpoint_support_warning_fraction=args.endpoint_support_warning_fraction,
            endpoint_support_rejection_fraction=args.endpoint_support_rejection_fraction,
        )
    except DimensionCandidateError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_DETECTION_ERROR

    artifact_hashes = compute_consumed_artifact_hashes(args.planes_report, cloud_paths_by_index)
    report = new_dimension_candidate_report(
        args.scan_path, args.planes_report, str(planes_dir), detection_result, artifact_hashes
    )

    print(format_summary(report))

    if args.report:
        if is_inside_original_scans_dir(Path(args.report)):
            print(
                f"Error: refusing to write --report into an 'original' scan directory: {args.report}",
                file=sys.stderr,
            )
            return EXIT_REPORT_ERROR
        try:
            written_report = write_dimension_candidate_report(
                report, args.report, args.scan_path, overwrite=args.overwrite_report
            )
        except DimensionCandidateReportError as exc:
            print(f"Error writing report: {exc}", file=sys.stderr)
            return EXIT_REPORT_ERROR
        print(f"\nReport written to: {written_report}")

    if args.visualize:
        geometries = build_visualization_geometries(clouds_by_index, report)
        o3d.visualization.draw_geometries(
            geometries,
            window_name=f"SCANDALO - dimension candidates - {Path(args.scan_path).name}",
            width=1000,
            height=700,
        )

    return EXIT_OK


def main(argv=None) -> None:
    sys.exit(run(argv))


if __name__ == "__main__":
    main()
