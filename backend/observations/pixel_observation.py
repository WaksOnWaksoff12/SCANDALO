"""Pixel-to-3D observation API with explicit failure statuses (Virgin 9, Parts B+C).

Reuses the already source-verified, already empirically-validated
back-projection math in backend/experiments/pixel_to_3d_validation.py
(see docs/registration_validation_need_ni_waks.md) rather than
reimplementing it. This module adds the RegisteredFrame-aware
validation layer around that math: checking frame-id agreement,
calibration/pose availability, pixel validity, depth validity, and
coordinate-convention support, and reporting exactly which one failed
instead of raising a generic error or silently returning a wrong
point.

Nothing here ever fabricates a depth value, a calibration value, or a
coordinate. A status other than VALID always means "no 3D point was
computed," never "a best-guess point was computed."
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional, Tuple

from experiments.pixel_to_3d_validation import (
    project_depth_pixel_to_camera_frame,
    scale_intrinsics_to_depth_resolution,
    transform_point,
)
from observations.registered_frame import RegisteredFrame


class ObservationStatus(Enum):
    VALID = "valid"
    NO_DEPTH = "no_depth"
    INVALID_PIXEL = "invalid_pixel"
    MISSING_CALIBRATION = "missing_calibration"
    MISSING_POSE = "missing_pose"
    UNMATCHED_FRAME = "unmatched_frame"
    UNSUPPORTED_CONVENTION = "unsupported_convention"


@dataclass(frozen=True)
class PixelObservation:
    status: ObservationStatus
    frame_id: Optional[int]
    pixel_u: float
    pixel_v: float
    point_xyz: Optional[Tuple[float, float, float]] = None
    coordinate_frame: Optional[str] = None
    units: Optional[str] = None
    detail: str = ""
    provenance: Dict[str, Any] = field(default_factory=dict)


def _failure(
    status: ObservationStatus, frame_id: Optional[int], pixel_u: float, pixel_v: float, detail: str
) -> PixelObservation:
    return PixelObservation(
        status=status, frame_id=frame_id, pixel_u=pixel_u, pixel_v=pixel_v, detail=detail
    )


def observe_pixel(
    frame: RegisteredFrame,
    pixel_u: float,
    pixel_v: float,
    depth_value_mm: Optional[float],
    *,
    expected_frame_id: Optional[int] = None,
    max_depth_mm: Optional[float] = None,
) -> PixelObservation:
    """Observe one depth pixel of `frame` as a 3D point, or report
    exactly why it could not be observed.

    `expected_frame_id`, if given, must equal frame.frame_id -- this
    lets a caller pass a frame alongside separately-sourced depth data
    and have an accidental mismatch reported as UNMATCHED_FRAME rather
    than silently computed against the wrong frame.

    `max_depth_mm`, if given, rejects (as NO_DEPTH) any depth value
    above it. This module sets NO default -- the broader real-data
    audit in docs/virgin9_geometric_integration.md found real pixels
    in this scan with depth values of 12-16+ meters (far beyond this
    scan's own previously-established ~0.4-3.8m plausible range),
    which back-project correctly given that input to points far from
    the real structure. That is a depth-sensor/decode outlier, not a
    math error, and this module does not invent a default plausible-
    range threshold on the caller's behalf -- a sensible bound differs
    scan to scan and is the caller's judgment call to supply.
    """
    if not isinstance(frame, RegisteredFrame):
        raise TypeError(f"frame must be a RegisteredFrame, got {type(frame).__name__}")

    if expected_frame_id is not None and expected_frame_id != frame.frame_id:
        return _failure(
            ObservationStatus.UNMATCHED_FRAME,
            frame.frame_id,
            pixel_u,
            pixel_v,
            f"expected_frame_id={expected_frame_id} does not match frame.frame_id={frame.frame_id}",
        )

    if not frame.supports_camera_optical_world_convention():
        return _failure(
            ObservationStatus.UNSUPPORTED_CONVENTION,
            frame.frame_id,
            pixel_u,
            pixel_v,
            f"frame.coordinate_frame is not the supported camera-optical/world convention: "
            f"{frame.coordinate_frame!r}",
        )

    if not frame.has_usable_calibration():
        return _failure(
            ObservationStatus.MISSING_CALIBRATION,
            frame.frame_id,
            pixel_u,
            pixel_v,
            "frame has no usable calibration (missing/non-positive intrinsics, "
            "missing RGB dimensions, or calibration_status is MISSING)",
        )

    if not frame.has_usable_pose():
        return _failure(
            ObservationStatus.MISSING_POSE,
            frame.frame_id,
            pixel_u,
            pixel_v,
            "frame has no camera_world_pose",
        )

    if (
        not math.isfinite(pixel_u)
        or not math.isfinite(pixel_v)
        or (frame.depth_width is not None and not (0 <= pixel_u < frame.depth_width))
        or (frame.depth_height is not None and not (0 <= pixel_v < frame.depth_height))
    ):
        return _failure(
            ObservationStatus.INVALID_PIXEL,
            frame.frame_id,
            pixel_u,
            pixel_v,
            f"pixel ({pixel_u}, {pixel_v}) is non-finite or outside the depth image "
            f"({frame.depth_width}x{frame.depth_height})",
        )

    if depth_value_mm is None or not math.isfinite(depth_value_mm) or depth_value_mm <= 0:
        return _failure(
            ObservationStatus.NO_DEPTH,
            frame.frame_id,
            pixel_u,
            pixel_v,
            f"depth_value_mm={depth_value_mm!r} is missing, non-finite, zero, or negative",
        )

    if max_depth_mm is not None and depth_value_mm > max_depth_mm:
        return _failure(
            ObservationStatus.NO_DEPTH,
            frame.frame_id,
            pixel_u,
            pixel_v,
            f"depth_value_mm={depth_value_mm!r} exceeds caller-supplied max_depth_mm={max_depth_mm!r}",
        )

    depth_width = frame.depth_width if frame.depth_width is not None else frame.rgb_width
    depth_height = frame.depth_height if frame.depth_height is not None else frame.rgb_height
    depth_fx, depth_fy, depth_cx, depth_cy = scale_intrinsics_to_depth_resolution(
        frame.rgb_fx, frame.rgb_fy, frame.rgb_cx, frame.rgb_cy,
        frame.rgb_width, frame.rgb_height, depth_width, depth_height,
    )

    camera_point = project_depth_pixel_to_camera_frame(
        depth_value_mm, pixel_u, pixel_v, depth_fx, depth_fy, depth_cx, depth_cy
    )
    if camera_point is None:
        return _failure(
            ObservationStatus.NO_DEPTH,
            frame.frame_id,
            pixel_u,
            pixel_v,
            "back-projection rejected this depth value as invalid",
        )

    world_point = transform_point(camera_point, frame.camera_world_pose)

    return PixelObservation(
        status=ObservationStatus.VALID,
        frame_id=frame.frame_id,
        pixel_u=pixel_u,
        pixel_v=pixel_v,
        point_xyz=world_point,
        coordinate_frame=frame.coordinate_frame,
        units=frame.units,
        detail="",
        provenance={
            "source_session_id": frame.source_session_id,
            "scan_id": frame.scan_id,
            "pose_source": frame.pose_source,
            "depth_correspondence_method": frame.depth_correspondence_method,
            "depth_correspondence_verified": frame.depth_correspondence_verified,
        },
    )


def pixel_observation_to_dict(observation: PixelObservation) -> Dict[str, Any]:
    if not isinstance(observation, PixelObservation):
        raise TypeError(f"Expected a PixelObservation, got {type(observation).__name__}")
    return {
        "status": observation.status.value,
        "frame_id": observation.frame_id,
        "pixel": [observation.pixel_u, observation.pixel_v],
        "point_xyz": list(observation.point_xyz) if observation.point_xyz is not None else None,
        "coordinate_frame": observation.coordinate_frame,
        "units": observation.units,
        "detail": observation.detail,
        "provenance": dict(observation.provenance),
    }
