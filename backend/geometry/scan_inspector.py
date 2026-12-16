"""Inspect loaded 3D scan geometry (triangle meshes and point clouds).

Reports only properties observed on the geometry as returned by
scan_loader.load_scan() -- nothing here mutates the geometry (no
recentring, scaling, rotation, or simplification), and no coordinate unit
is ever assumed. See CLAUDE.md section 8: a bounding box is not
automatically a validated physical dimension.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import List, Optional, Tuple

import numpy as np

from geometry.scan_loader import GeometryType, LoadedScan

# Attached whenever a bounding box is reported, so a caller never mistakes a
# raw geometric extent for a validated physical dimension (e.g. wall width).
BOUNDING_BOX_DISCLAIMER = (
    "Bounding-box extent is a raw geometric measurement of the scanned "
    "point/vertex data. It is NOT a validated physical dimension (e.g. a "
    "wall width or height) without independent verification."
)

UNVERIFIED_UNITS_NOTE = (
    "Coordinate units are unverified. RTAB-Map/ARKit exports are typically "
    "in meters, but this has not been confirmed for this specific file."
)


@dataclass
class BoundingBox:
    min: Tuple[float, float, float]
    max: Tuple[float, float, float]
    extent: Tuple[float, float, float]

    def to_dict(self) -> dict:
        return {
            "min": list(self.min),
            "max": list(self.max),
            "extent": list(self.extent),
        }


@dataclass
class ScanInspectionResult:
    source_path: str
    geometry_type: str  # "mesh" or "point_cloud"

    # Mesh-specific; left None when geometry_type is not "mesh".
    vertex_count: Optional[int] = None
    triangle_count: Optional[int] = None
    has_vertex_normals: Optional[bool] = None
    has_vertex_colors: Optional[bool] = None
    has_triangle_uvs: Optional[bool] = None
    has_texture_or_material: Optional[bool] = None

    # Point-cloud-specific; left None when geometry_type is not "point_cloud".
    point_count: Optional[int] = None
    has_point_colors: Optional[bool] = None
    has_point_normals: Optional[bool] = None

    bounding_box: Optional[BoundingBox] = None
    coordinate_units: str = "unverified"
    warnings: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Return a plain-dict, JSON-serializable representation."""
        data = asdict(self)
        data["bounding_box"] = self.bounding_box.to_dict() if self.bounding_box else None
        return data


def inspect_scan(loaded: LoadedScan) -> ScanInspectionResult:
    """Inspect a LoadedScan's geometry without modifying it."""
    if loaded.geometry_type is GeometryType.MESH:
        return _inspect_mesh(loaded)
    return _inspect_point_cloud(loaded)


def _bounding_box_for(geometry, count: int) -> Tuple[Optional[BoundingBox], Optional[str]]:
    """Compute min/max/extent bounds for a mesh or point cloud.

    Returns (bounding_box, warning). When the geometry has no
    vertices/points, Open3D's get_min_bound()/get_max_bound() return a
    degenerate [0, 0, 0] without raising -- reporting that as a real
    bounding box would be misleading, so this returns (None, warning)
    instead whenever count == 0.
    """
    if count == 0:
        return None, "Geometry has no vertices/points; bounding box not computed."

    min_bound = geometry.get_min_bound()
    max_bound = geometry.get_max_bound()
    min_xyz = tuple(float(v) for v in min_bound)
    max_xyz = tuple(float(v) for v in max_bound)
    extent = tuple(mx - mn for mn, mx in zip(min_xyz, max_xyz))
    return BoundingBox(min=min_xyz, max=max_xyz, extent=extent), None


def _inspect_mesh(loaded: LoadedScan) -> ScanInspectionResult:
    mesh = loaded.geometry
    warnings: List[str] = []

    vertex_count = len(mesh.vertices)
    triangle_count = len(mesh.triangles)
    has_vertex_normals = mesh.has_vertex_normals()
    has_vertex_colors = mesh.has_vertex_colors()
    has_triangle_uvs = mesh.has_triangle_uvs()
    # Open3D's OBJ reader always inserts a 0x0 placeholder image into
    # mesh.textures (and assigns triangle_material_ids == 0) even when the
    # file has no real material/texture at all -- so neither
    # "len(textures) > 0" nor "material_id >= 0" reliably means a texture
    # is present. Checking the actual pixel dimensions of each texture does.
    has_texture_or_material = any(
        np.asarray(texture).ndim >= 2 and np.asarray(texture).shape[0] > 0
        for texture in mesh.textures
    )

    if vertex_count == 0:
        warnings.append("Mesh contains no vertices.")
    elif triangle_count == 0:
        warnings.append("Mesh has vertices but no triangle/face data (no topology).")

    if has_vertex_normals and len(mesh.vertex_normals) != vertex_count:
        warnings.append(
            f"Vertex normal count ({len(mesh.vertex_normals)}) does not match "
            f"vertex count ({vertex_count})."
        )
    if has_vertex_colors and len(mesh.vertex_colors) != vertex_count:
        warnings.append(
            f"Vertex color count ({len(mesh.vertex_colors)}) does not match "
            f"vertex count ({vertex_count})."
        )
    expected_uv_count = triangle_count * 3
    if has_triangle_uvs and len(mesh.triangle_uvs) != expected_uv_count:
        warnings.append(
            f"Triangle UV count ({len(mesh.triangle_uvs)}) does not match the "
            f"count expected for {triangle_count} triangles ({expected_uv_count})."
        )
    if has_texture_or_material and not has_triangle_uvs:
        warnings.append(
            "Texture or material data is present but no UV coordinates were "
            "found to map it onto the mesh."
        )

    bbox, bbox_warning = _bounding_box_for(mesh, vertex_count)
    if bbox_warning:
        warnings.append(bbox_warning)

    notes = [UNVERIFIED_UNITS_NOTE]
    if bbox is not None:
        notes.append(BOUNDING_BOX_DISCLAIMER)

    return ScanInspectionResult(
        source_path=str(loaded.path),
        geometry_type=GeometryType.MESH.value,
        vertex_count=vertex_count,
        triangle_count=triangle_count,
        has_vertex_normals=has_vertex_normals,
        has_vertex_colors=has_vertex_colors,
        has_triangle_uvs=has_triangle_uvs,
        has_texture_or_material=has_texture_or_material,
        bounding_box=bbox,
        warnings=warnings,
        notes=notes,
    )


def _inspect_point_cloud(loaded: LoadedScan) -> ScanInspectionResult:
    cloud = loaded.geometry
    warnings: List[str] = []

    point_count = len(cloud.points)
    has_colors = cloud.has_colors()
    has_normals = cloud.has_normals()

    if point_count == 0:
        warnings.append("Point cloud contains no points.")
    if has_colors and len(cloud.colors) != point_count:
        warnings.append(
            f"Point color count ({len(cloud.colors)}) does not match point "
            f"count ({point_count})."
        )
    if has_normals and len(cloud.normals) != point_count:
        warnings.append(
            f"Point normal count ({len(cloud.normals)}) does not match point "
            f"count ({point_count})."
        )

    bbox, bbox_warning = _bounding_box_for(cloud, point_count)
    if bbox_warning:
        warnings.append(bbox_warning)

    notes = [UNVERIFIED_UNITS_NOTE]
    if bbox is not None:
        notes.append(BOUNDING_BOX_DISCLAIMER)

    return ScanInspectionResult(
        source_path=str(loaded.path),
        geometry_type=GeometryType.POINT_CLOUD.value,
        point_count=point_count,
        has_point_colors=has_colors,
        has_point_normals=has_normals,
        bounding_box=bbox,
        warnings=warnings,
        notes=notes,
    )
