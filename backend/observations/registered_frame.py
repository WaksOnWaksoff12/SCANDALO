"""Generic registered-frame data contract (Virgin 9, Part A).

A RegisteredFrame packages everything the pixel-to-3D math in
backend/experiments/pixel_to_3d_validation.py needs for ONE frame/node,
plus explicit provenance/status fields, so a caller never has to
separately track which pose, which calibration, and which depth image
actually belong together, or silently assume a scan's identity.

This is a plain data contract, not a loader: nothing here reads a
file from disk. A future adapter that parses real exported RGB/depth/
calibration/pose files into a RegisteredFrame belongs elsewhere (kept
out of version control per this project's rule against committing
real scan data or private frame-level assets); this module stays
testable with synthetic values alone.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional

import numpy as np

DEFAULT_COORDINATE_FRAME = (
    "RTAB-Map world/map frame, camera optical convention (x right, y down, "
    "z forward), as produced by rtabmap-export --poses_camera --opt 2. See "
    "docs/registration_validation_need_ni_waks.md."
)
DEFAULT_UNITS = (
    "meters (internally consistent with RTAB-Map's own pipeline; NOT "
    "validated against a physical reference -- see "
    "docs/registration_readiness_need_ni_waks.md section 4)."
)


class RegisteredFrameError(Exception):
    """Raised when a RegisteredFrame cannot be safely constructed, or when
    frames that must share a scan/session identity do not."""


class CalibrationStatus(Enum):
    VERIFIED_OFFICIAL_EXPORT = "verified_official_export"
    PRESENT_UNVERIFIED = "present_unverified"
    MISSING = "missing"


@dataclass(frozen=True)
class RegisteredFrame:
    frame_id: int
    timestamp: float
    source_session_id: str

    map_id: Optional[int] = None
    project_id: Optional[str] = None
    scan_id: Optional[str] = None
    scan_identity_confirmed: bool = False

    rgb_width: Optional[int] = None
    rgb_height: Optional[int] = None
    depth_width: Optional[int] = None
    depth_height: Optional[int] = None
    depth_correspondence_method: str = ""
    depth_correspondence_verified: bool = False

    rgb_fx: Optional[float] = None
    rgb_fy: Optional[float] = None
    rgb_cx: Optional[float] = None
    rgb_cy: Optional[float] = None
    calibration_status: CalibrationStatus = CalibrationStatus.MISSING

    camera_world_pose: Optional[np.ndarray] = None  # 4x4; camera-optical frame, world/map frame
    pose_source: str = ""
    coordinate_frame: str = DEFAULT_COORDINATE_FRAME
    units: str = DEFAULT_UNITS

    provenance: Dict[str, Any] = field(default_factory=dict)

    def has_usable_calibration(self) -> bool:
        return (
            self.calibration_status != CalibrationStatus.MISSING
            and self.rgb_fx is not None
            and self.rgb_fy is not None
            and self.rgb_cx is not None
            and self.rgb_cy is not None
            and self.rgb_width is not None
            and self.rgb_height is not None
            and self.rgb_fx > 0
            and self.rgb_fy > 0
        )

    def has_usable_pose(self) -> bool:
        return self.camera_world_pose is not None

    def supports_camera_optical_world_convention(self) -> bool:
        """True only if this frame's coordinate_frame matches the one
        convention this package's pixel-observation API supports (a
        camera-optical-frame pose already expressed in the world/map
        frame). A frame using some other convention (e.g. a base-frame
        pose requiring a separate local_transform step) must not be
        silently projected as if it were this one -- see
        backend/observations/pixel_observation.py's
        UNSUPPORTED_CONVENTION status."""
        return self.coordinate_frame == DEFAULT_COORDINATE_FRAME


def build_registered_frame(
    frame_id: int,
    timestamp: float,
    source_session_id: str,
    *,
    map_id: Optional[int] = None,
    project_id: Optional[str] = None,
    scan_id: Optional[str] = None,
    scan_identity_confirmed: bool = False,
    rgb_width: Optional[int] = None,
    rgb_height: Optional[int] = None,
    depth_width: Optional[int] = None,
    depth_height: Optional[int] = None,
    depth_correspondence_method: str = "",
    depth_correspondence_verified: bool = False,
    rgb_fx: Optional[float] = None,
    rgb_fy: Optional[float] = None,
    rgb_cx: Optional[float] = None,
    rgb_cy: Optional[float] = None,
    calibration_status: CalibrationStatus = CalibrationStatus.MISSING,
    camera_world_pose: Optional[Any] = None,
    pose_source: str = "",
    coordinate_frame: str = DEFAULT_COORDINATE_FRAME,
    units: str = DEFAULT_UNITS,
    provenance: Optional[Dict[str, Any]] = None,
) -> RegisteredFrame:
    """Build a RegisteredFrame, validating every field eagerly rather than
    letting a malformed value surface later as a confusing math error.

    Never invents a missing value: every optional field left as None
    stays None, and calibration_status/camera_world_pose are not
    inferred from whether individual fields happen to be present.
    """
    if isinstance(frame_id, bool) or not isinstance(frame_id, int):
        raise RegisteredFrameError(f"frame_id must be an int, got {frame_id!r}")
    if not isinstance(timestamp, (int, float)) or isinstance(timestamp, bool) or not np.isfinite(timestamp):
        raise RegisteredFrameError(f"timestamp must be a finite number, got {timestamp!r}")
    if not source_session_id:
        raise RegisteredFrameError("source_session_id must be a non-empty string")

    if scan_identity_confirmed and scan_id is None:
        raise RegisteredFrameError(
            "scan_identity_confirmed=True requires a scan_id; identity cannot "
            "be 'confirmed' for an unnamed scan."
        )

    for name, value in (
        ("rgb_width", rgb_width),
        ("rgb_height", rgb_height),
        ("depth_width", depth_width),
        ("depth_height", depth_height),
    ):
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value <= 0):
            raise RegisteredFrameError(f"{name} must be a positive int or None, got {value!r}")

    for name, value in (
        ("rgb_fx", rgb_fx),
        ("rgb_fy", rgb_fy),
        ("rgb_cx", rgb_cx),
        ("rgb_cy", rgb_cy),
    ):
        if value is not None and not np.isfinite(value):
            raise RegisteredFrameError(f"{name} must be finite or None, got {value!r}")

    if not isinstance(calibration_status, CalibrationStatus):
        raise RegisteredFrameError(
            f"calibration_status must be a CalibrationStatus, got {calibration_status!r}"
        )

    validated_pose = None
    if camera_world_pose is not None:
        validated_pose = np.asarray(camera_world_pose, dtype=float)
        if validated_pose.shape != (4, 4):
            raise RegisteredFrameError(
                f"camera_world_pose must be a 4x4 matrix, got shape {validated_pose.shape}"
            )
        if not np.all(np.isfinite(validated_pose)):
            raise RegisteredFrameError("camera_world_pose contains non-finite values")

    return RegisteredFrame(
        frame_id=frame_id,
        timestamp=float(timestamp),
        source_session_id=str(source_session_id),
        map_id=map_id,
        project_id=project_id,
        scan_id=scan_id,
        scan_identity_confirmed=bool(scan_identity_confirmed),
        rgb_width=rgb_width,
        rgb_height=rgb_height,
        depth_width=depth_width,
        depth_height=depth_height,
        depth_correspondence_method=depth_correspondence_method,
        depth_correspondence_verified=bool(depth_correspondence_verified),
        rgb_fx=rgb_fx,
        rgb_fy=rgb_fy,
        rgb_cx=rgb_cx,
        rgb_cy=rgb_cy,
        calibration_status=calibration_status,
        camera_world_pose=validated_pose,
        pose_source=pose_source,
        coordinate_frame=coordinate_frame,
        units=units,
        provenance=dict(provenance) if provenance else {},
    )


_REQUIRED_MAPPING_KEYS = ("frame_id", "timestamp", "source_session_id")


def build_registered_frame_from_mapping(data: Mapping[str, Any]) -> RegisteredFrame:
    """Build a RegisteredFrame from a plain mapping (e.g. a parsed JSON
    object), as an alternative entry point to the keyword-argument
    constructor above -- for callers whose own source structure is a
    dict rather than explicit keyword arguments. Produces an identical
    RegisteredFrame to build_registered_frame() given the same values;
    unknown keys are rejected rather than silently ignored.
    """
    missing = [key for key in _REQUIRED_MAPPING_KEYS if key not in data]
    if missing:
        raise RegisteredFrameError(f"mapping is missing required key(s): {missing}")

    calibration_status = data.get("calibration_status", CalibrationStatus.MISSING)
    if isinstance(calibration_status, str):
        try:
            calibration_status = CalibrationStatus(calibration_status)
        except ValueError as exc:
            raise RegisteredFrameError(f"unknown calibration_status: {calibration_status!r}") from exc

    known_keys = set(_REQUIRED_MAPPING_KEYS) | {
        "map_id", "project_id", "scan_id", "scan_identity_confirmed",
        "rgb_width", "rgb_height", "depth_width", "depth_height",
        "depth_correspondence_method", "depth_correspondence_verified",
        "rgb_fx", "rgb_fy", "rgb_cx", "rgb_cy", "calibration_status",
        "camera_world_pose", "pose_source", "coordinate_frame", "units",
        "provenance",
    }
    unknown = set(data.keys()) - known_keys
    if unknown:
        raise RegisteredFrameError(f"mapping has unknown key(s): {sorted(unknown)}")

    kwargs = {k: v for k, v in data.items() if k not in _REQUIRED_MAPPING_KEYS}
    kwargs["calibration_status"] = calibration_status
    return build_registered_frame(
        data["frame_id"], data["timestamp"], data["source_session_id"], **kwargs
    )


def registered_frame_to_dict(frame: RegisteredFrame) -> Dict[str, Any]:
    if not isinstance(frame, RegisteredFrame):
        raise RegisteredFrameError(f"Expected a RegisteredFrame, got {type(frame).__name__}")
    return {
        "frame_id": frame.frame_id,
        "timestamp": frame.timestamp,
        "source_session_id": frame.source_session_id,
        "map_id": frame.map_id,
        "project_id": frame.project_id,
        "scan_id": frame.scan_id,
        "scan_identity_confirmed": frame.scan_identity_confirmed,
        "rgb_size": [frame.rgb_width, frame.rgb_height],
        "depth_size": [frame.depth_width, frame.depth_height],
        "depth_correspondence_method": frame.depth_correspondence_method,
        "depth_correspondence_verified": frame.depth_correspondence_verified,
        "intrinsics_rgb_resolution": {
            "fx": frame.rgb_fx, "fy": frame.rgb_fy, "cx": frame.rgb_cx, "cy": frame.rgb_cy,
        },
        "calibration_status": frame.calibration_status.value,
        "camera_world_pose": (
            frame.camera_world_pose.tolist() if frame.camera_world_pose is not None else None
        ),
        "pose_source": frame.pose_source,
        "coordinate_frame": frame.coordinate_frame,
        "units": frame.units,
        "provenance": dict(frame.provenance),
    }


def require_consistent_scan(frames: List[RegisteredFrame]) -> None:
    """Raise RegisteredFrameError if the given frames do not all share
    the same source_session_id and scan_id -- guards against silently
    mixing frames from two different scans (e.g. NEED NI WAKS and any
    other named scan) into one computation."""
    if not frames:
        return
    first = frames[0]
    for frame in frames[1:]:
        if frame.source_session_id != first.source_session_id or frame.scan_id != first.scan_id:
            raise RegisteredFrameError(
                "frames come from different scans/sessions: "
                f"(session={first.source_session_id!r}, scan_id={first.scan_id!r}) vs "
                f"(session={frame.source_session_id!r}, scan_id={frame.scan_id!r})"
            )
