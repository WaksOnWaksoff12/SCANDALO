"""Command-line interface for inspecting a 3D scan file.

Usage:
    python backend/cli_inspect.py <scan_path> [--report PATH [--overwrite-report]] [--visualize]

Example:
    python backend/cli_inspect.py "scans/original/JOHN RICK BARRACKS.obj" \\
        --report "scans/processed/barracks_inspection.json" --visualize

Exit codes: 0 on success; 1 if the scan could not be loaded; 2 if the
report could not be written. argparse itself exits 2 on bad arguments.
No visualization window opens unless --visualize is passed.
"""

from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path

import open3d as o3d

from geometry.report import ReportWriteError, write_report
from geometry.scan_inspector import ScanInspectionResult, inspect_scan
from geometry.scan_loader import ScanLoadError, load_scan

EXIT_OK = 0
EXIT_LOAD_ERROR = 1
EXIT_REPORT_ERROR = 2


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli_inspect.py",
        description=(
            "Load and inspect a 3D scan file (OBJ mesh, PLY mesh/point cloud, "
            "or PCD point cloud)."
        ),
    )
    parser.add_argument("scan_path", help="Path to the scan file to inspect.")
    parser.add_argument(
        "--report",
        metavar="PATH",
        help="Write a JSON inspection report to PATH.",
    )
    parser.add_argument(
        "--overwrite-report",
        action="store_true",
        help="Allow --report to overwrite an existing file at PATH.",
    )
    parser.add_argument(
        "--visualize",
        action="store_true",
        help="Open an interactive Open3D viewer window showing the loaded geometry.",
    )
    return parser


def format_summary(result: ScanInspectionResult) -> str:
    lines = [
        f"Source file  : {result.source_path}",
        f"Geometry type: {result.geometry_type}",
    ]

    if result.geometry_type == "mesh":
        lines += [
            f"Vertices               : {result.vertex_count}",
            f"Triangles              : {result.triangle_count}",
            f"Vertex normals present : {result.has_vertex_normals}",
            f"Vertex colors present  : {result.has_vertex_colors}",
            f"Triangle UVs present   : {result.has_triangle_uvs}",
            f"Texture/material present: {result.has_texture_or_material}",
        ]
    else:
        lines += [
            f"Points               : {result.point_count}",
            f"Point colors present : {result.has_point_colors}",
            f"Point normals present: {result.has_point_normals}",
        ]

    if result.bounding_box is not None:
        bbox = result.bounding_box
        lines += [
            f"Bounding box min    : {bbox.min}",
            f"Bounding box max    : {bbox.max}",
            f"Bounding box extent : {bbox.extent}",
        ]
    else:
        lines.append("Bounding box: not available (no geometry).")

    lines.append(f"Coordinate units: {result.coordinate_units}")

    if result.warnings:
        lines.append("Warnings:")
        lines += [f"  - {w}" for w in result.warnings]
    if result.notes:
        lines.append("Notes:")
        lines += [f"  - {n}" for n in result.notes]

    return "\n".join(lines)


def prepare_mesh_for_visualization(geometry):
    """Return a version of `geometry` whose textures the legacy Open3D
    visualizer can actually display.

    Open3D's legacy draw_geometries()/Visualizer only samples
    mesh.textures[0]; it does not multiplex multiple texture slots by
    triangle_material_ids the way the mesh's own geometric data does. An
    OBJ loaded through Open3D can end up with more than one entry in
    mesh.textures (e.g. an empty 0x0 placeholder at index 0 alongside the
    file's real texture at a later index) -- in that case the legacy
    viewer renders flat gray even though the real texture and its UVs
    loaded correctly. Compacting to only the texture(s) actually used,
    with the first one moved to index 0, fixes that without altering any
    coordinate, triangle, UV, or pixel data.

    Returns the same object unchanged for point clouds and for meshes
    that already have 0 or 1 textures (no copy made in that case). For
    meshes with multiple textures, returns a deep copy -- the original
    LoadedScan geometry (used by inspect_scan/write_report) is never
    mutated.
    """
    if not isinstance(geometry, o3d.geometry.TriangleMesh):
        return geometry
    if len(geometry.textures) <= 1:
        return geometry

    material_ids = list(geometry.triangle_material_ids)
    used_ids = sorted(set(material_ids))
    if used_ids == [0]:
        return geometry
    if any(mid < 0 or mid >= len(geometry.textures) for mid in used_ids):
        # Out-of-range material id on a malformed mesh -- leave as-is
        # rather than risk an IndexError during display prep.
        return geometry

    remap = {old_id: new_id for new_id, old_id in enumerate(used_ids)}
    mesh_copy = copy.deepcopy(geometry)
    mesh_copy.textures = [geometry.textures[old_id] for old_id in used_ids]
    mesh_copy.triangle_material_ids = o3d.utility.IntVector(
        [remap[mid] for mid in material_ids]
    )
    return mesh_copy


def run(argv=None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        loaded = load_scan(args.scan_path)
    except ScanLoadError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_LOAD_ERROR

    result = inspect_scan(loaded)
    print(format_summary(result))

    if args.report:
        try:
            written_path = write_report(result, args.report, overwrite=args.overwrite_report)
        except ReportWriteError as exc:
            print(f"Error writing report: {exc}", file=sys.stderr)
            return EXIT_REPORT_ERROR
        print(f"\nReport written to: {written_path}")

    if args.visualize:
        display_geometry = prepare_mesh_for_visualization(loaded.geometry)
        o3d.visualization.draw_geometries(
            [display_geometry],
            window_name=f"SCANDALO - {Path(args.scan_path).name}",
            width=1000,
            height=700,
        )

    return EXIT_OK


def main(argv=None) -> None:
    sys.exit(run(argv))


if __name__ == "__main__":
    main()
