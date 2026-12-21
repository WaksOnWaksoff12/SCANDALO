"""Minimal pixel-to-3D back-projection prototype for a single, bounded
registration-validation experiment on the recovered "NEED NI WAKS" scan.

This module reimplements, in Python, the exact per-pixel depth
back-projection formula found verbatim in RTAB-Map's own source
(corelib/src/util3d.cpp, function `projectDepthTo3D`, BSD-licensed,
Copyright Mathieu Labbe / IntRoLab, Universite de Sherbrooke):

    pt.x = (x - cx) * depth / fx
    pt.y = (y - cy) * depth / fy
    pt.z = depth

where depth is in metres and (x, y) are (column, row) pixel indices.
RTAB-Map's own CameraModel::project() doc states this depth value is
"in meters", and its own depthFromCloud/rgbdFromCloud docs state a
CV_16UC1 depth image stores millimetres -- so a 16-bit depth PNG value
must be divided by 1000.0 before use here.

The returned point is in the camera's OPTICAL frame (RTAB-Map's own
cloudFromDepth doc: "in the camera's optical coordinate system"). This
module deliberately does NOT apply RTAB-Map's `local_transform`
(camera-to-base) itself, because its exact direction is ambiguous in
RTAB-Map's own source comments (see
docs/registration_validation_need_ni_waks.md). Instead, callers are
expected to use RTAB-Map's own exported `--poses_camera` output, which
already gives each node's camera-OPTICAL-frame pose directly in the
world/map frame -- sidestepping that ambiguity entirely for this
experiment.

Nothing here is part of, or imported by, backend/geometry or
backend/measurements. This is a one-off validation prototype, not
Virgin 9 and not a production pipeline component.
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np


def project_depth_pixel_to_camera_frame(
    depth_value_mm: Optional[float],
    u: float,
    v: float,
    fx: float,
    fy: float,
    cx: float,
    cy: float,
) -> Optional[tuple[float, float, float]]:
    """Back-project one depth pixel into the camera's optical frame.

    Matches RTAB-Map's projectDepthTo3D exactly (see module docstring).
    Returns None for missing/zero/negative/non-finite depth, matching
    RTAB-Map's own "invalid or <= 0 -> NaN" behavior, except we signal
    it with None rather than NaN so a caller cannot accidentally treat
    an invalid point as real data.
    """
    if depth_value_mm is None or not math.isfinite(depth_value_mm) or depth_value_mm <= 0:
        return None
    if not all(math.isfinite(v_) for v_ in (u, v, fx, fy, cx, cy)):
        raise ValueError("pixel coordinates and intrinsics must be finite")
    if fx == 0 or fy == 0:
        raise ValueError("fx and fy must be non-zero")

    depth_m = depth_value_mm / 1000.0
    x = (u - cx) * depth_m / fx
    y = (v - cy) * depth_m / fy
    z = depth_m
    return (x, y, z)


def scale_intrinsics_to_depth_resolution(
    fx: float,
    fy: float,
    cx: float,
    cy: float,
    rgb_width: int,
    rgb_height: int,
    depth_width: int,
    depth_height: int,
) -> tuple[float, float, float, float]:
    """Scale RGB-resolution intrinsics down to the depth image's resolution.

    RTAB-Map's own cloudFromDepth/cloudFromDepthRGB scale fx, fy, cx, cy
    per-axis by (depth_dimension / rgb_dimension). This implementation
    uses the exact real-valued ratio (e.g. 192/720 = 0.266666...) rather
    than an integer-truncated one, because this scan's RGB:depth ratio
    (720x960 : 192x256) is exactly 3.75 on both axes -- not an integer
    -- so a ratio computed via integer division would silently be wrong.
    Whether RTAB-Map's own C++ uses integer or floating-point division
    here was not independently source-confirmed (see the registration-
    validation report); using the precise ratio is the mathematically
    correct choice for a non-integer scan like this one regardless.
    """
    if rgb_width <= 0 or rgb_height <= 0 or depth_width <= 0 or depth_height <= 0:
        raise ValueError("all widths/heights must be positive")

    ratio_x = depth_width / rgb_width
    ratio_y = depth_height / rgb_height
    return (fx * ratio_x, fy * ratio_y, cx * ratio_x, cy * ratio_y)


def quaternion_to_rotation_matrix(qx: float, qy: float, qz: float, qw: float) -> np.ndarray:
    """Standard Hamilton-convention unit-quaternion to 3x3 rotation matrix.

    This is ordinary linear algebra (not an RTAB-Map-specific
    convention), but the quaternion is still normalized defensively
    since a pose file is external data.
    """
    if not all(math.isfinite(v) for v in (qx, qy, qz, qw)):
        raise ValueError("quaternion components must be finite")
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if norm < 1e-9:
        raise ValueError("quaternion has near-zero norm")
    qx, qy, qz, qw = (qx / norm, qy / norm, qz / norm, qw / norm)

    return np.array(
        [
            [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
            [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
            [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
        ]
    )


def pose_to_transform_matrix(
    x: float, y: float, z: float, qx: float, qy: float, qz: float, qw: float
) -> np.ndarray:
    """Build a 4x4 homogeneous transform from a translation + quaternion pose row."""
    if not all(math.isfinite(v) for v in (x, y, z)):
        raise ValueError("translation components must be finite")
    rotation = quaternion_to_rotation_matrix(qx, qy, qz, qw)
    transform = np.eye(4)
    transform[:3, :3] = rotation
    transform[:3, 3] = (x, y, z)
    return transform


def transform_point(point_xyz: tuple[float, float, float], transform_4x4: np.ndarray) -> tuple[float, float, float]:
    """Apply a 4x4 homogeneous transform to a single 3D point."""
    if transform_4x4.shape != (4, 4):
        raise ValueError("transform must be a 4x4 matrix")
    if not all(math.isfinite(c) for c in point_xyz):
        raise ValueError("point coordinates must be finite")

    homogeneous = np.array([point_xyz[0], point_xyz[1], point_xyz[2], 1.0])
    result = transform_4x4 @ homogeneous
    return (float(result[0]), float(result[1]), float(result[2]))


def camera_pixel_to_world_point(
    depth_value_mm: Optional[float],
    u: float,
    v: float,
    depth_fx: float,
    depth_fy: float,
    depth_cx: float,
    depth_cy: float,
    camera_world_pose: np.ndarray,
) -> Optional[tuple[float, float, float]]:
    """Full pipeline: depth pixel -> camera-optical-frame point -> world point.

    `camera_world_pose` must already be the camera's OPTICAL-frame pose
    in the world/map frame (e.g. from RTAB-Map's own `--poses_camera`
    export), not a robot/base-frame pose -- see module docstring for
    why this avoids needing RTAB-Map's ambiguous local_transform.
    """
    camera_point = project_depth_pixel_to_camera_frame(depth_value_mm, u, v, depth_fx, depth_fy, depth_cx, depth_cy)
    if camera_point is None:
        return None
    return transform_point(camera_point, camera_world_pose)


def require_matching_frame_ids(requested_id: int, **ids_by_source: int) -> None:
    """Guard against silently mixing data from two different frame/node ids.

    Raises ValueError naming every source whose id does not match
    `requested_id`, rather than letting a caller proceed with
    accidentally mismatched RGB/depth/pose/calibration data.
    """
    mismatches = {source: value for source, value in ids_by_source.items() if value != requested_id}
    if mismatches:
        details = ", ".join(f"{source}={value}" for source, value in sorted(mismatches.items()))
        raise ValueError(f"frame id mismatch: requested id={requested_id}, but {details}")
