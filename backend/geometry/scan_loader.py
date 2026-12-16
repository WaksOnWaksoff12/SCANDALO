"""Load 3D scan geometry (OBJ meshes, PLY meshes/point clouds, PCD point clouds).

Open3D's readers do not raise exceptions on malformed input — a corrupt or
empty file typically loads "successfully" as empty geometry with a warning
printed to stderr. This module treats that as a failure and raises
ScanLoadError instead, so problems surface to the caller rather than being
silently ignored.

Nothing here modifies the source file on disk; each loader only reads it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Union

import open3d as o3d

SUPPORTED_EXTENSIONS = {".obj", ".ply", ".pcd"}

# PLY headers are plain ASCII text and always small; this bounds how many
# lines we will scan before concluding the header is malformed.
_MAX_PLY_HEADER_LINES = 1000


class GeometryType(Enum):
    MESH = "mesh"
    POINT_CLOUD = "point_cloud"


class ScanLoadError(Exception):
    """Raised when a scan file cannot be located, classified, or loaded reliably."""


@dataclass
class LoadedScan:
    path: Path
    geometry_type: GeometryType
    geometry: Union["o3d.geometry.TriangleMesh", "o3d.geometry.PointCloud"]


def load_scan(path: Union[str, Path]) -> LoadedScan:
    """Load a scan file and classify its geometry.

    Supported formats: .obj (triangle mesh), .pcd (point cloud),
    .ply (mesh or point cloud, classified from the file's own header).

    Raises ScanLoadError for a missing/empty/unsupported file, or one that
    fails to load as valid geometry of its expected type.
    """
    path = Path(path)

    if not path.exists():
        raise ScanLoadError(f"Scan file does not exist: {path}")
    if not path.is_file():
        raise ScanLoadError(f"Scan path is not a file: {path}")
    if path.stat().st_size == 0:
        raise ScanLoadError(f"Scan file is empty: {path}")

    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ScanLoadError(
            f"Unsupported scan format '{suffix}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}"
        )

    if suffix == ".obj":
        return _load_obj(path)
    if suffix == ".pcd":
        return _load_pcd(path)
    return _load_ply(path)


def _load_obj(path: Path) -> LoadedScan:
    mesh = o3d.io.read_triangle_mesh(str(path))
    if not mesh.has_vertices():
        raise ScanLoadError(f"OBJ file loaded but contains no vertices (likely corrupt): {path}")
    return LoadedScan(path=path, geometry_type=GeometryType.MESH, geometry=mesh)


def _load_pcd(path: Path) -> LoadedScan:
    cloud = o3d.io.read_point_cloud(str(path))
    if not cloud.has_points():
        raise ScanLoadError(f"PCD file loaded but contains no points (likely corrupt): {path}")
    return LoadedScan(path=path, geometry_type=GeometryType.POINT_CLOUD, geometry=cloud)


def _load_ply(path: Path) -> LoadedScan:
    """Load a PLY file as a mesh or point cloud.

    A PLY triangle mesh file also contains a 'vertex' element, so calling
    read_point_cloud() on it first would succeed and silently discard the
    face/topology data. To avoid that, the geometry type is determined from
    the PLY header itself (does it declare a non-empty 'face' element?)
    before deciding which Open3D reader to use.
    """
    geometry_type = _classify_ply(path)

    if geometry_type is GeometryType.MESH:
        mesh = o3d.io.read_triangle_mesh(str(path))
        if not mesh.has_vertices():
            raise ScanLoadError(f"PLY mesh loaded but contains no vertices: {path}")
        if not mesh.has_triangles():
            raise ScanLoadError(
                f"PLY header declared face data but Open3D read no triangles: {path}"
            )
        return LoadedScan(path=path, geometry_type=GeometryType.MESH, geometry=mesh)

    cloud = o3d.io.read_point_cloud(str(path))
    if not cloud.has_points():
        raise ScanLoadError(f"PLY point cloud loaded but contains no points: {path}")
    return LoadedScan(path=path, geometry_type=GeometryType.POINT_CLOUD, geometry=cloud)


def _classify_ply(path: Path) -> GeometryType:
    """Classify a PLY file as mesh or point cloud from its own header.

    PLY headers are always plain ASCII text ending in an 'end_header' line,
    even when the payload after it is binary. We parse that header's
    'element' declarations directly rather than probing with a reader, which
    is the only way to tell a mesh PLY (has a 'face' element) from a plain
    point-cloud PLY (no 'face' element, or one declared with zero faces)
    without risking a silent mis-load.
    """
    try:
        with open(path, "rb") as f:
            magic = f.readline().strip()
            if magic != b"ply":
                raise ScanLoadError(f"Not a valid PLY file (missing 'ply' magic header): {path}")

            vertex_count = None
            face_count = None
            found_end_header = False

            for _ in range(_MAX_PLY_HEADER_LINES):
                raw_line = f.readline()
                if not raw_line:
                    break  # EOF before end_header; handled below
                try:
                    line = raw_line.decode("ascii").strip()
                except UnicodeDecodeError as exc:
                    raise ScanLoadError(f"PLY header is not valid ASCII text: {path}") from exc

                if line == "end_header":
                    found_end_header = True
                    break

                parts = line.split()
                if len(parts) == 3 and parts[0] == "element":
                    element_name, count_str = parts[1], parts[2]
                    try:
                        count = int(count_str)
                    except ValueError:
                        raise ScanLoadError(f"Malformed PLY element declaration: {line!r} in {path}")
                    if element_name == "vertex":
                        vertex_count = count
                    elif element_name == "face":
                        face_count = count
    except OSError as exc:
        raise ScanLoadError(f"Could not read PLY file: {path}") from exc

    if not found_end_header:
        raise ScanLoadError(f"PLY header is malformed or missing 'end_header': {path}")
    if vertex_count is None:
        raise ScanLoadError(
            f"PLY header declares no 'vertex' element; cannot classify geometry: {path}"
        )

    if face_count is not None and face_count > 0:
        return GeometryType.MESH
    return GeometryType.POINT_CLOUD
