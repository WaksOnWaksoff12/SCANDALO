"""Command-line interface for Virgin 4 manual point-to-point measurement.

Point-cloud inputs only -- preprocess an OBJ/mesh scan through
cli_preprocess.py (Virgin 2) first to get a .ply point cloud.

Usage:
    python backend/cli_measure.py <scan_path>
        (--point-a-index N | --point-a-coordinate X,Y,Z)
        (--point-b-index N | --point-b-coordinate X,Y,Z)
        [--snap-a-plane-report PATH --snap-a-plane-cloud PATH
         --snap-a-plane-index N --snap-a-mode nearest|projected]
        [--snap-b-plane-report PATH --snap-b-plane-cloud PATH
         --snap-b-plane-index N --snap-b-mode nearest|projected]
        [--angle-tolerance-deg DEG]
        [--report PATH [--overwrite-report]]
        [--visualize]

Each endpoint is given either by index into the loaded cloud
(--point-a-index, an actually-observed point) or by a raw coordinate
(--point-a-coordinate "X,Y,Z", not assumed to lie on the surface -- its
distance to the nearest real point is always reported). Snapping an
endpoint to a Virgin 3 detected plane requires ALL FOUR of its
--snap-*-plane-report/--snap-*-plane-cloud/--snap-*-plane-index/
--snap-*-mode flags together: the JSON report (for source/quality
cross-checks) AND the actual saved plane_<index>.ply inlier cloud
(written by cli_detect_planes.py's --save-planes-dir) -- see
measurements/plane_snapping.py for why a JSON report alone is not
sufficient for safe snapping. A mismatched or unverifiable plane is
REJECTED outright, not merely warned about.

NOT implemented in this CLI, by design (documented here rather than
silently omitted): interactive 3D point picking (clicking a point in a
viewer). Endpoints are specified only via the flags above. Do not treat
any visualization opened by --visualize as supporting mouse-based
picking -- it does not.

Visualization notes (updated after manual testing found the original
thin line and missing distance readout):
* The measurement segment is drawn as a thin 3D cylinder (not a
  LineSet line), since Open3D's legacy OpenGL viewer does not reliably
  render LineSet line width on every machine.
* The distance and its (unverified) coordinate units are drawn as a 3D
  text label near the segment's midpoint, built from
  o3d.t.geometry.TriangleMesh.create_text(...).to_legacy() -- an actual
  triangle mesh rendered through the same legacy OpenGL path as the
  rest of the scene, NOT the Filament/OffscreenRenderer path (confirmed
  broken on this machine in Virgin 1). This label is a static 3D
  object placed beside the segment; it is NOT a camera-facing billboard
  or a screen-space HUD overlay, and the legacy viewer has no reliable
  way to add one. The same distance and units are also always printed
  to the terminal immediately before the viewer opens, so the number is
  never only available inside the 3D view.
* A zero-length measurement (both endpoints resolve to the same
  coordinate) omits the cylinder (there is no direction to build one
  from) but still draws both endpoint markers and the distance label.

Example (no snapping):
    python backend/cli_measure.py "scans/processed/barracks_cloud.ply" \\
        --point-a-index 0 --point-b-index 1000 \\
        --report "scans/processed/barracks_measurement.json" --visualize

Example (snapping point B to a previously detected plane):
    python backend/cli_measure.py "scans/processed/barracks_cloud.ply" \\
        --point-a-index 0 \\
        --point-b-coordinate "1.0,2.0,3.0" \\
        --snap-b-plane-report "scans/processed/barracks_planes.json" \\
        --snap-b-plane-cloud "scans/processed/barracks_planes/plane_00.ply" \\
        --snap-b-plane-index 0 --snap-b-mode projected

Exit codes: 0 success; 1 scan could not be loaded, or loaded as a mesh
(not supported here -- see cli_preprocess.py); 2 an endpoint could not
be built (invalid index/coordinate, or incomplete snap-flag group);
3 a plane snap was rejected (source mismatch, inlier-count mismatch,
geometric-consistency failure, or a quality-report/correspondence
mismatch); 4 the JSON report could not be written. argparse itself
exits 2 on bad arguments.

Per CLAUDE.md sections 3 and 8: coordinate units are never assumed, no
measurement here is validated against a physical reference, and a
snapped endpoint's plane residuals are reported only as plane-fit
quality indicators, never a calibrated uncertainty bound -- see the
standing notes every written report carries
(measurements/measurement_quality.py).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
import open3d as o3d

from geometry.point_cloud_writer import is_inside_original_scans_dir
from geometry.scan_loader import GeometryType, ScanLoadError, load_scan
from measurements.distance_measurement import DistanceMeasurementError, measure_point_to_point
from measurements.measurement_point import (
    MeasurementPointError,
    point_from_cloud_index,
    point_from_coordinate,
)
from measurements.measurement_quality import (
    MeasurementQualityError,
    build_measurement_quality_report,
)
from measurements.measurement_report import (
    MeasurementReportError,
    new_measurement_report,
    write_measurement_report,
)
from measurements.plane_snapping import PlaneSnapError, snap_to_plane, verify_plane_correspondence

EXIT_OK = 0
EXIT_LOAD_ERROR = 1
EXIT_ENDPOINT_ERROR = 2
EXIT_SNAP_ERROR = 3
EXIT_REPORT_ERROR = 4

_POINT_A_COLOR = (0.90, 0.10, 0.10)
_POINT_B_COLOR = (0.10, 0.40, 0.90)
_SEGMENT_COLOR = (0.95, 0.80, 0.10)
# Fixed after a visibility review: Open3D's legacy viewer defaults its
# background to pure white (RenderOption().background_color == [1, 1, 1]
# -- confirmed by direct inspection). A white label was therefore
# invisible against that background by construction, regardless of its
# size or placement. Black gives strong contrast against both the white
# default background and the light-gray point-cloud backdrop below.
_LABEL_COLOR = (0.0, 0.0, 0.0)
_BACKGROUND_COLOR = (0.75, 0.75, 0.75)
_SPHERE_RADIUS_FRACTION_OF_DIAGONAL = 0.01
_MIN_SPHERE_RADIUS = 1e-6
_CYLINDER_RADIUS_FRACTION_OF_DIAGONAL = 0.003
_MIN_CYLINDER_RADIUS = 1e-6
_ZERO_LENGTH_EPSILON = 1e-9
# This is the rendered HEIGHT of one row of label text (a fraction of
# the cloud's own bounding-box diagonal) -- NOT the overall label
# bounding-box size. See _build_distance_label_mesh()'s docstring for
# why that distinction matters.
_LABEL_HEIGHT_FRACTION_OF_DIAGONAL = 0.02
_MIN_LABEL_HEIGHT = 1e-6
_LABEL_OFFSET_FRACTION_OF_DIAGONAL = 0.015


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli_measure.py",
        description=(
            "Manually measure the Euclidean distance between two points on a "
            "point cloud, optionally snapping either endpoint to a previously "
            "detected Virgin 3 plane, and report/visualize/save the result. "
            "Point-cloud inputs only. No interactive 3D picking."
        ),
    )
    parser.add_argument("scan_path", help="Path to a point-cloud scan file (e.g. a .ply).")

    group_a = parser.add_mutually_exclusive_group(required=True)
    group_a.add_argument("--point-a-index", type=int, metavar="N")
    group_a.add_argument("--point-a-coordinate", metavar="X,Y,Z")

    group_b = parser.add_mutually_exclusive_group(required=True)
    group_b.add_argument("--point-b-index", type=int, metavar="N")
    group_b.add_argument("--point-b-coordinate", metavar="X,Y,Z")

    parser.add_argument("--snap-a-plane-report", metavar="PATH")
    parser.add_argument("--snap-a-plane-cloud", metavar="PATH")
    parser.add_argument("--snap-a-plane-index", type=int, metavar="N")
    parser.add_argument("--snap-a-mode", choices=["nearest", "projected"])

    parser.add_argument("--snap-b-plane-report", metavar="PATH")
    parser.add_argument("--snap-b-plane-cloud", metavar="PATH")
    parser.add_argument("--snap-b-plane-index", type=int, metavar="N")
    parser.add_argument("--snap-b-mode", choices=["nearest", "projected"])

    parser.add_argument("--angle-tolerance-deg", type=float, metavar="DEG")

    parser.add_argument("--report", metavar="PATH")
    parser.add_argument("--overwrite-report", action="store_true")

    parser.add_argument("--visualize", action="store_true")
    return parser


def _parse_coordinate_arg(spec: str) -> Tuple[float, float, float]:
    parts = spec.split(",")
    if len(parts) != 3:
        raise ValueError(f"Coordinate must have exactly 3 comma-separated components, got '{spec}'.")
    try:
        return tuple(float(part.strip()) for part in parts)  # type: ignore[return-value]
    except ValueError as exc:
        raise ValueError(f"Could not parse coordinate '{spec}': {exc}") from exc


def _build_raw_endpoint(cloud, scan_path, index_arg: Optional[int], coordinate_arg: Optional[str]):
    if index_arg is not None:
        return point_from_cloud_index(cloud, index_arg, str(scan_path))
    coordinate = _parse_coordinate_arg(coordinate_arg)
    return point_from_coordinate(coordinate, str(scan_path), reference_cloud=cloud)


def _maybe_snap_endpoint(
    point,
    scan_path,
    plane_report_path: Optional[str],
    plane_cloud_path: Optional[str],
    plane_index: Optional[int],
    mode: Optional[str],
    angle_tolerance_deg: Optional[float],
    label: str,
):
    given = (plane_report_path, plane_cloud_path, plane_index, mode)
    num_given = sum(value is not None for value in given)
    if num_given == 0:
        return point, None
    if num_given != 4:
        raise ValueError(
            f"To snap point {label.upper()} to a plane, all of "
            f"--snap-{label}-plane-report, --snap-{label}-plane-cloud, "
            f"--snap-{label}-plane-index, and --snap-{label}-mode must be "
            "given together."
        )

    try:
        plane_cloud = o3d.io.read_point_cloud(str(plane_cloud_path))
    except Exception as exc:  # Open3D's own read failures are not consistently typed.
        raise PlaneSnapError(f"Could not read plane cloud '{plane_cloud_path}': {exc}") from exc
    if not plane_cloud.has_points():
        raise PlaneSnapError(f"Plane cloud file has no points: {plane_cloud_path}")

    try:
        with open(plane_report_path, encoding="utf-8") as f:
            report = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise PlaneSnapError(
            f"Could not read plane-detection report '{plane_report_path}': {exc}"
        ) from exc

    correspondence_kwargs = {}
    if angle_tolerance_deg is not None:
        correspondence_kwargs["angle_tolerance_deg"] = angle_tolerance_deg

    correspondence = verify_plane_correspondence(
        plane_cloud, report, plane_index, str(scan_path), **correspondence_kwargs
    )
    # Fixed after a safety review: use the SAME source_label as the
    # unsnapped endpoint (str(scan_path)), not a "::plane_N"-suffixed
    # variant. verify_plane_correspondence() above has already confirmed
    # this plane cloud corresponds to this same scan, so the two endpoints
    # genuinely share a source; the plane/snap details are still fully
    # recorded in the point's own `details` (surfaced by _format_endpoint()
    # below). A differing label would otherwise make measurement_quality's
    # "different sources" check fire as a false positive on every snapped
    # measurement.
    snapped = snap_to_plane(point, plane_cloud, correspondence, mode, str(scan_path))
    return snapped, correspondence


def _rotation_matrix_aligning_z_to(direction: np.ndarray) -> np.ndarray:
    """Rotation matrix mapping the +Z axis onto the given unit vector,
    via Rodrigues' rotation formula. open3d's create_cylinder() always
    builds its cylinder along +Z -- this is purely a rendering
    convenience to orient that cylinder along the actual A->B direction,
    and is not a claim about which axis is "up" (CLAUDE.md: never assume
    Z is gravity)."""
    z_axis = np.array([0.0, 0.0, 1.0])
    cos_angle = float(np.clip(np.dot(z_axis, direction), -1.0, 1.0))
    if cos_angle > 1.0 - 1e-12:
        return np.eye(3)
    if cos_angle < -1.0 + 1e-12:
        # 180 degrees opposite: any axis perpendicular to +Z works as
        # the rotation axis.
        return np.diag([1.0, -1.0, -1.0])
    axis = np.cross(z_axis, direction)
    axis = axis / np.linalg.norm(axis)
    angle = np.arccos(cos_angle)
    k_matrix = np.array(
        [
            [0.0, -axis[2], axis[1]],
            [axis[2], 0.0, -axis[0]],
            [-axis[1], axis[0], 0.0],
        ]
    )
    return np.eye(3) + np.sin(angle) * k_matrix + (1.0 - np.cos(angle)) * (k_matrix @ k_matrix)


def _perpendicular_offset_direction(direction: np.ndarray) -> np.ndarray:
    """An arbitrary-but-deterministic unit vector perpendicular to
    `direction`, used only to place the distance-text label beside the
    measurement segment so it does not overlap the segment itself -- a
    cosmetic placement choice, not an up-axis or gravity claim."""
    reference = np.array([0.0, 0.0, 1.0])
    if abs(float(np.dot(direction, reference))) > 1.0 - 1e-6:
        reference = np.array([0.0, 1.0, 0.0])
    perpendicular = np.cross(direction, reference)
    norm = np.linalg.norm(perpendicular)
    if norm < 1e-12:
        return np.array([1.0, 0.0, 0.0])
    return perpendicular / norm


def _build_distance_label_mesh(text: str, target_height: float, position: np.ndarray):
    """A legacy-renderable 3D text mesh reading `text`, scaled so one row
    of its characters is `target_height` tall, and translated to
    `position`. Built via
    o3d.t.geometry.TriangleMesh.create_text(...).to_legacy() -- this uses
    the ordinary (tensor) triangle-mesh API but the RESULT is converted
    to a plain legacy TriangleMesh and rendered through the same legacy
    OpenGL path as the rest of the scene. It is NOT the Filament /
    OffscreenRenderer path (confirmed non-functional on this machine --
    see Virgin 1's handoff), so using it here does not reintroduce that
    problem. The label is a static mesh, not a camera-facing billboard --
    by default it lies in the world XY plane, facing the same direction
    Open3D's own default camera looks from (confirmed by inspecting a
    fresh Visualizer's default camera extrinsic: it looks along -Z), so
    it reads face-on from that default view without needing a rotation.

    IMPORTANT (found during a visibility review, Virgin 4): create_text's
    raw output is NOT cubic -- its width (local X) grows with the length
    of `text`, but its height (local Y) is a FIXED per-character value
    independent of string length (confirmed by direct inspection: an
    11-character string and a 1-character string both measured ~10-11
    units tall, but 7 and 194 units wide respectively). Scaling the whole
    mesh by its own bounding-box DIAGONAL -- as an earlier version of
    this function did -- lets a long string's width dominate that
    diagonal, which then shrinks the rendered character HEIGHT to a tiny
    fraction of what was intended (observed: ~16x too small against the
    real barracks scan, i.e. a label that was technically rendered but
    practically invisible). Scaling by the raw mesh's own Y-extent
    instead keeps character height exactly at `target_height` regardless
    of how long the distance/units string is."""
    label_mesh = o3d.t.geometry.TriangleMesh.create_text(text, depth=1).to_legacy()
    label_bbox = label_mesh.get_axis_aligned_bounding_box()
    raw_height = float(
        np.asarray(label_bbox.get_max_bound())[1] - np.asarray(label_bbox.get_min_bound())[1]
    )
    label_mesh.translate(-label_bbox.get_center())
    if raw_height > 1e-12:
        label_mesh.scale(target_height / raw_height, center=(0.0, 0.0, 0.0))
    label_mesh.translate(position)
    label_mesh.paint_uniform_color(_LABEL_COLOR)
    label_mesh.compute_vertex_normals()
    return label_mesh


def build_measurement_visualization_geometries(cloud, point_a, point_b, distance, coordinate_units):
    """Copies only -- never mutates `cloud` or either endpoint. Returns
    [background_cloud, sphere_at_a (red), sphere_at_b (blue),
    (connecting cylinder (yellow), if the two endpoints differ),
    distance+units text label (black)].

    Sphere radius, cylinder radius, and label character height are each
    a fixed fraction of the cloud's own bounding-box diagonal purely for
    on-screen legibility -- not a measurement and not a claim about
    physical scale. If the two endpoints coincide (a zero-length
    measurement), the cylinder is omitted (there is no A->B direction to
    build or orient one from) but the markers and the distance label
    (reading a value of 0) are still drawn."""
    background = o3d.geometry.PointCloud(cloud)
    background.paint_uniform_color(_BACKGROUND_COLOR)

    bbox = cloud.get_axis_aligned_bounding_box()
    diagonal = float(np.linalg.norm(np.asarray(bbox.get_max_bound()) - np.asarray(bbox.get_min_bound())))
    sphere_radius = max(diagonal * _SPHERE_RADIUS_FRACTION_OF_DIAGONAL, _MIN_SPHERE_RADIUS)

    sphere_a = o3d.geometry.TriangleMesh.create_sphere(radius=sphere_radius)
    sphere_a.translate(np.array(point_a.coordinate))
    sphere_a.paint_uniform_color(_POINT_A_COLOR)
    sphere_a.compute_vertex_normals()

    sphere_b = o3d.geometry.TriangleMesh.create_sphere(radius=sphere_radius)
    sphere_b.translate(np.array(point_b.coordinate))
    sphere_b.paint_uniform_color(_POINT_B_COLOR)
    sphere_b.compute_vertex_normals()

    geometries = [background, sphere_a, sphere_b]

    coord_a = np.array(point_a.coordinate)
    coord_b = np.array(point_b.coordinate)
    segment_vector = coord_b - coord_a
    segment_length = float(np.linalg.norm(segment_vector))
    midpoint = (coord_a + coord_b) / 2.0

    if segment_length > _ZERO_LENGTH_EPSILON:
        direction = segment_vector / segment_length
        cylinder_radius = max(diagonal * _CYLINDER_RADIUS_FRACTION_OF_DIAGONAL, _MIN_CYLINDER_RADIUS)
        cylinder = o3d.geometry.TriangleMesh.create_cylinder(radius=cylinder_radius, height=segment_length)
        cylinder.rotate(_rotation_matrix_aligning_z_to(direction), center=(0.0, 0.0, 0.0))
        cylinder.translate(midpoint)
        cylinder.paint_uniform_color(_SEGMENT_COLOR)
        cylinder.compute_vertex_normals()
        geometries.append(cylinder)
        label_offset_direction = _perpendicular_offset_direction(direction)
    else:
        # No segment direction exists for a zero-length measurement --
        # use a fixed fallback offset direction for the label instead of
        # guessing one.
        label_offset_direction = np.array([0.0, 0.0, 1.0])

    label_height = max(diagonal * _LABEL_HEIGHT_FRACTION_OF_DIAGONAL, _MIN_LABEL_HEIGHT)
    label_offset = max(diagonal * _LABEL_OFFSET_FRACTION_OF_DIAGONAL, label_height)
    label_position = midpoint + label_offset_direction * label_offset
    label_text = f"{distance:.6g} ({coordinate_units})"
    label_mesh = _build_distance_label_mesh(label_text, label_height, label_position)
    geometries.append(label_mesh)

    return geometries


def _format_endpoint(endpoint_dict) -> str:
    text = (
        f"{endpoint_dict['coordinate']} "
        f"(provenance: {endpoint_dict['provenance']}, source: {endpoint_dict['source_label']})"
    )
    snap_mode = endpoint_dict["details"].get("snap_mode")
    if snap_mode:
        text += (
            f" [snapped: {snap_mode} to plane {endpoint_dict['details']['plane_index']}, "
            f"displacement {endpoint_dict['details']['snap_displacement']:.6g}]"
        )
    return text


def format_summary(report) -> str:
    data = report.to_dict()
    lines = [
        f"Source file: {data['metadata']['source_path']}",
        f"Coordinate units: {data['metadata']['coordinate_units']}",
        "",
        f"Point A: {_format_endpoint(data['endpoints']['point_a'])}",
        f"Point B: {_format_endpoint(data['endpoints']['point_b'])}",
        "",
        f"Distance: {data['measurement']['distance']:.6g}",
        f"Delta (B - A): {data['measurement']['delta']}",
        f"Midpoint: {data['measurement']['midpoint']}",
    ]
    if data["warnings"]:
        lines.append("")
        lines.append("Warnings:")
        for warning in data["warnings"]:
            lines.append(f"  WARNING: {warning}")
    lines.append("")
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

    try:
        point_a = _build_raw_endpoint(cloud, args.scan_path, args.point_a_index, args.point_a_coordinate)
        point_b = _build_raw_endpoint(cloud, args.scan_path, args.point_b_index, args.point_b_coordinate)
    except (MeasurementPointError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_ENDPOINT_ERROR

    try:
        point_a, correspondence_a = _maybe_snap_endpoint(
            point_a,
            args.scan_path,
            args.snap_a_plane_report,
            args.snap_a_plane_cloud,
            args.snap_a_plane_index,
            args.snap_a_mode,
            args.angle_tolerance_deg,
            "a",
        )
        point_b, correspondence_b = _maybe_snap_endpoint(
            point_b,
            args.scan_path,
            args.snap_b_plane_report,
            args.snap_b_plane_cloud,
            args.snap_b_plane_index,
            args.snap_b_mode,
            args.angle_tolerance_deg,
            "b",
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_ENDPOINT_ERROR
    except PlaneSnapError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_SNAP_ERROR

    try:
        measurement = measure_point_to_point(point_a, point_b)
    except DistanceMeasurementError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_ENDPOINT_ERROR

    try:
        quality = build_measurement_quality_report(
            measurement,
            plane_correspondence_a=correspondence_a,
            plane_correspondence_b=correspondence_b,
        )
    except MeasurementQualityError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_SNAP_ERROR

    report = new_measurement_report(args.scan_path, measurement, quality)
    print(format_summary(report))

    if args.report:
        if is_inside_original_scans_dir(Path(args.report)):
            print(
                f"Error: refusing to write --report into an 'original' scan "
                f"directory: {args.report}",
                file=sys.stderr,
            )
            return EXIT_REPORT_ERROR
        try:
            written_report = write_measurement_report(
                report, args.report, args.scan_path, overwrite=args.overwrite_report
            )
        except MeasurementReportError as exc:
            print(f"Error writing report: {exc}", file=sys.stderr)
            return EXIT_REPORT_ERROR
        print(f"Report written to: {written_report}")

    if args.visualize:
        geometries = build_measurement_visualization_geometries(
            cloud, point_a, point_b, measurement.distance, measurement.coordinate_units
        )
        print("")
        print(
            f"Opening viewer -- measured distance: {measurement.distance:.6g} "
            f"({measurement.coordinate_units} units, unverified). The same figure "
            "is drawn as a 3D label beside the measurement segment in the viewer; "
            "the legacy Open3D viewer has no screen-space HUD, so that label is a "
            "static 3D object, not a camera-facing overlay."
        )
        o3d.visualization.draw_geometries(
            geometries,
            window_name=f"SCANDALO - measurement - {Path(args.scan_path).name}",
            width=1000,
            height=700,
        )

    return EXIT_OK


def main(argv=None) -> None:
    sys.exit(run(argv))


if __name__ == "__main__":
    main()
