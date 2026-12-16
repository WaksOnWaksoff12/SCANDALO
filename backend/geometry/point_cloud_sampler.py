"""Sample point clouds from the surface of a triangle mesh.

This is Virgin 2, Stage 2A: mesh -> point cloud surface sampling, using
Open3D's own samplers (uniform and Poisson-disk) rather than any custom
geometry code. Nothing here mutates the input mesh -- vertices, triangle
connectivity, UVs, materials, and textures are left exactly as loaded.
A dedicated preservation test in test_point_cloud_sampler.py enforces this
with before/after snapshots, not just this docstring claim (see
scan_inspector.py / CLAUDE.md section 8 for the same project-wide rule).

A sampled point cloud is a discrete approximation of the mesh surface, not
a substitute for the original scan geometry: it does not preserve exact
vertex positions or triangle topology, and it carries over color/normal
data only in the limited way described below. Keep the original mesh for
anything that depends on exact scan geometry.

A scan already loaded as a point cloud (scan_loader.GeometryType.POINT_CLOUD)
does not need this module at all -- it already is a point cloud. Pass it
through unchanged to later preprocessing stages instead of sampling it.

Color/normal/texture survival, verified empirically against Open3D 0.20.0
(see the Stage 2A engineering report, and test_point_cloud_sampler.py's
color/normal-carryover tests, for the investigation):
  - Per-vertex colors (mesh.vertex_colors), if present, ARE carried onto
    the sampled points.
  - Per-vertex normals (mesh.vertex_normals), if present, ARE carried onto
    the sampled points (unless use_triangle_normal=True is requested, in
    which case triangle normals are used instead).
  - UV-mapped texture-image color is NEVER carried onto the sampled points
    by Open3D's samplers. A mesh with only a texture image and UVs (no
    vertex colors) -- which is the case for our real RTAB-Map/OBJ export --
    produces a colorless point cloud. Projecting each sampled point's
    barycentric UV onto the texture image to recover color is NOT
    implemented here; see the Stage 2A report for why this was deferred.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from numbers import Integral
from typing import List

import numpy as np
import open3d as o3d

# A scan already loaded as a point cloud does not need sampling -- it
# already is a point cloud. This note is exposed as a constant (rather than
# only living in the module docstring) so callers/reports can surface it
# verbatim, the same convention scan_inspector.py uses for its disclaimers.
POINT_CLOUD_INPUT_NOTE = (
    "This module samples points from a mesh surface. A scan already loaded "
    "as a point cloud does not need sampling -- it already is a point "
    "cloud. Pass it through unchanged instead of calling this module."
)

SAMPLING_IS_APPROXIMATION_NOTE = (
    "A sampled point cloud is a discrete approximation of the mesh surface, "
    "not the original scan geometry. It does not preserve exact vertex "
    "positions or triangle topology, and (beyond per-vertex colors/normals, "
    "if the source mesh had them) it carries no material or texture data. "
    "Keep the original mesh for anything that depends on exact scan "
    "geometry; use the sampled cloud only for point-cloud-based "
    "preprocessing and measurement experiments."
)


class SamplingMethod(Enum):
    UNIFORM = "uniform"
    POISSON_DISK = "poisson_disk"


_SUPPORTED_METHODS = {method.value for method in SamplingMethod}


class PointCloudSamplingError(Exception):
    """Raised when a mesh cannot be sampled into a point cloud."""


@dataclass
class SamplingResult:
    """Everything a caller needs to know about one sampling call --
    including whether color/normal data actually survived, so that is
    never left to be silently assumed."""

    point_cloud: "o3d.geometry.PointCloud"
    method: str
    requested_points: int
    sampled_point_count: int

    source_had_vertex_colors: bool
    source_had_vertex_normals: bool
    source_had_triangle_uvs: bool
    source_had_texture_image: bool

    colors_carried_over: bool
    normals_carried_over: bool

    warnings: List[str] = field(default_factory=list)


def sample_mesh_to_point_cloud(
    mesh: "o3d.geometry.TriangleMesh",
    number_of_points: int,
    method: str = SamplingMethod.UNIFORM.value,
    use_triangle_normal: bool = False,
    poisson_init_factor: float = 5.0,
) -> SamplingResult:
    """Sample `number_of_points` points from `mesh`'s surface.

    `method`: "uniform" (open3d sample_points_uniformly) or "poisson_disk"
    (open3d sample_points_poisson_disk, blue-noise spacing; slower, more
    evenly distributed). `poisson_init_factor` is only used for the
    poisson_disk method (ignored otherwise).

    `use_triangle_normal`: if True, assigns each sampled point the flat
    normal of the triangle it came from instead of an interpolated vertex
    normal. Only meaningful when the source mesh has normals; passed
    straight through to Open3D.

    Does not mutate `mesh`. Raises PointCloudSamplingError for an
    unsupported input type, an unsupported method, a non-positive
    `number_of_points`, a mesh with no vertices or no triangles, or a
    sampling result that came back empty or with non-finite coordinates
    (both signs of degenerate mesh geometry, e.g. a mesh that is only
    zero-area triangles).
    """
    _validate_mesh(mesh)
    _validate_number_of_points(number_of_points)
    method_value = _validate_method(method)

    source_had_vertex_colors = mesh.has_vertex_colors()
    source_had_vertex_normals = mesh.has_vertex_normals()
    source_had_triangle_uvs = mesh.has_triangle_uvs()
    source_had_texture_image = _has_real_texture_image(mesh)

    try:
        if method_value == SamplingMethod.UNIFORM.value:
            sampled = mesh.sample_points_uniformly(
                number_of_points=number_of_points,
                use_triangle_normal=use_triangle_normal,
            )
        else:
            sampled = mesh.sample_points_poisson_disk(
                number_of_points=number_of_points,
                init_factor=poisson_init_factor,
                use_triangle_normal=use_triangle_normal,
            )
    except RuntimeError as exc:
        raise PointCloudSamplingError(f"Open3D failed to sample the mesh: {exc}") from exc

    points = np.asarray(sampled.points)
    if points.size == 0:
        raise PointCloudSamplingError(
            "Sampling produced an empty point cloud from a non-empty mesh; "
            "the mesh may be degenerate (e.g. zero surface area)."
        )
    if not np.isfinite(points).all():
        raise PointCloudSamplingError(
            "Sampling produced non-finite point coordinates; the mesh may "
            "contain degenerate (zero-area or malformed) triangles."
        )

    colors_carried_over = sampled.has_colors()
    normals_carried_over = sampled.has_normals()
    warnings = _build_warnings(
        source_had_vertex_colors=source_had_vertex_colors,
        source_had_vertex_normals=source_had_vertex_normals,
        source_had_texture_image=source_had_texture_image,
        colors_carried_over=colors_carried_over,
        normals_carried_over=normals_carried_over,
    )

    return SamplingResult(
        point_cloud=sampled,
        method=method_value,
        requested_points=number_of_points,
        sampled_point_count=len(sampled.points),
        source_had_vertex_colors=source_had_vertex_colors,
        source_had_vertex_normals=source_had_vertex_normals,
        source_had_triangle_uvs=source_had_triangle_uvs,
        source_had_texture_image=source_had_texture_image,
        colors_carried_over=colors_carried_over,
        normals_carried_over=normals_carried_over,
        warnings=warnings,
    )


def _build_warnings(
    *,
    source_had_vertex_colors: bool,
    source_had_vertex_normals: bool,
    source_had_texture_image: bool,
    colors_carried_over: bool,
    normals_carried_over: bool,
) -> List[str]:
    warnings: List[str] = []

    if source_had_texture_image and not colors_carried_over:
        warnings.append(
            "Source mesh has a UV-mapped texture image, but Open3D's point "
            "samplers only carry per-vertex colors (mesh.vertex_colors) "
            "onto sampled points, not UV+texture-image color. The sampled "
            "point cloud has NO color data from the texture."
        )
    elif not source_had_vertex_colors and not source_had_texture_image:
        warnings.append(
            "Source mesh has no vertex colors and no texture image; the "
            "sampled point cloud has no color information by construction."
        )

    if source_had_vertex_colors and not colors_carried_over:
        warnings.append(
            "Source mesh has vertex colors, but the sampled point cloud "
            "came back with no colors. This is unexpected for Open3D's "
            "documented sampling behavior and should be investigated "
            "before trusting this result."
        )
    if source_had_vertex_normals and not normals_carried_over:
        warnings.append(
            "Source mesh has vertex normals, but the sampled point cloud "
            "came back with no normals. This is unexpected and should be "
            "investigated before trusting this result."
        )

    return warnings


def _validate_mesh(mesh) -> None:
    if not isinstance(mesh, o3d.geometry.TriangleMesh):
        raise PointCloudSamplingError(
            f"Expected an open3d.geometry.TriangleMesh, got {type(mesh).__name__}."
        )
    if len(mesh.vertices) == 0:
        raise PointCloudSamplingError(
            "Mesh has no vertices; cannot sample a point cloud from it."
        )
    if len(mesh.triangles) == 0:
        raise PointCloudSamplingError(
            "Mesh has vertices but no triangles (no surface topology); "
            "cannot sample a point cloud from it."
        )


def _validate_number_of_points(number_of_points) -> None:
    if isinstance(number_of_points, bool) or not isinstance(number_of_points, Integral):
        raise PointCloudSamplingError(
            f"number_of_points must be a positive int, got {number_of_points!r}."
        )
    if number_of_points <= 0:
        raise PointCloudSamplingError(
            f"number_of_points must be positive, got {number_of_points}."
        )


def _validate_method(method) -> str:
    if isinstance(method, SamplingMethod):
        return method.value
    if isinstance(method, str) and method in _SUPPORTED_METHODS:
        return method
    raise PointCloudSamplingError(
        f"Unsupported sampling method {method!r}. Supported: {sorted(_SUPPORTED_METHODS)}."
    )


def _has_real_texture_image(mesh: "o3d.geometry.TriangleMesh") -> bool:
    """Same texture-image-presence check as scan_inspector._inspect_mesh:
    Open3D's OBJ reader always inserts a 0x0 placeholder image into
    mesh.textures even when there is no real texture, so this checks the
    actual pixel dimensions rather than just len(mesh.textures) > 0.
    Duplicated here (not imported from scan_inspector) so this module has
    no dependency on, and makes no change to, Virgin 1 code."""
    return any(
        np.asarray(texture).ndim >= 2 and np.asarray(texture).shape[0] > 0
        for texture in mesh.textures
    )
