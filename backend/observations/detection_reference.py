"""Reference container for a future 2D AI model's output (Virgin 9, Part D).

This module exists only so a future 2D detector/segmenter's output has
a well-defined shape to arrive in. It intentionally ships NO model, NO
real detections, and NO conversion from a 2D detection into any 3D
point or physical dimension -- CLAUDE.md section 5 and this round's
own instructions are explicit that a detection's bounding-box center
must never be assumed to lie on the target component, and that a 2D
detection must never be automatically turned into a measurement.

Combining a Detection2DReference with a RegisteredFrame/PixelObservation
to get an actual 3D estimate of a detected component -- and deciding
which pixel(s) within a box or mask are trustworthy enough to
back-project -- is deliberately left unimplemented. That is real
future work (structural-component-aware sampling, not just "the
center pixel"), not something to guess at here.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple


class DetectionReferenceError(Exception):
    """Raised when a Detection2DReference cannot be safely constructed."""


@dataclass(frozen=True)
class Detection2DReference:
    frame_id: int
    class_label: str
    confidence: float
    image_coordinate_system: str
    bbox_xyxy: Optional[Tuple[float, float, float, float]] = None
    mask_reference: Optional[str] = None
    is_synthetic: bool = True
    notes: Tuple[str, ...] = field(default_factory=tuple)


def build_detection_reference(
    frame_id: int,
    class_label: str,
    confidence: float,
    image_coordinate_system: str,
    *,
    bbox_xyxy: Optional[Tuple[float, float, float, float]] = None,
    mask_reference: Optional[str] = None,
    is_synthetic: bool = True,
    notes: Optional[Tuple[str, ...]] = None,
) -> Detection2DReference:
    """Build a Detection2DReference, validating structure only.

    Exactly one of `bbox_xyxy` / `mask_reference` must be given -- this
    is a *reference* to wherever the real box/mask data lives (e.g. a
    file path or a database key for a mask), not the mask pixels
    themselves, and not a claim that either one has been checked
    against the target component's true extent.
    """
    if isinstance(frame_id, bool) or not isinstance(frame_id, int):
        raise DetectionReferenceError(f"frame_id must be an int, got {frame_id!r}")
    if not class_label:
        raise DetectionReferenceError("class_label must be a non-empty string")
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not math.isfinite(confidence):
        raise DetectionReferenceError(f"confidence must be a finite number, got {confidence!r}")
    if not (0.0 <= confidence <= 1.0):
        raise DetectionReferenceError(f"confidence must be in [0, 1], got {confidence!r}")
    if not image_coordinate_system:
        raise DetectionReferenceError(
            "image_coordinate_system must be a non-empty description (e.g. "
            "'original RGB pixel space, 720x960, origin top-left') -- it is "
            "never assumed."
        )

    if (bbox_xyxy is None) == (mask_reference is None):
        raise DetectionReferenceError(
            "exactly one of bbox_xyxy or mask_reference must be given, got "
            f"bbox_xyxy={bbox_xyxy!r}, mask_reference={mask_reference!r}"
        )

    if bbox_xyxy is not None:
        if len(bbox_xyxy) != 4 or not all(math.isfinite(v) for v in bbox_xyxy):
            raise DetectionReferenceError(f"bbox_xyxy must be 4 finite numbers, got {bbox_xyxy!r}")
        x1, y1, x2, y2 = bbox_xyxy
        if x2 <= x1 or y2 <= y1:
            raise DetectionReferenceError(
                f"bbox_xyxy must have x2>x1 and y2>y1, got {bbox_xyxy!r}"
            )
        bbox_xyxy = (float(x1), float(y1), float(x2), float(y2))

    if mask_reference is not None and not mask_reference:
        raise DetectionReferenceError("mask_reference must be a non-empty string if given")

    return Detection2DReference(
        frame_id=frame_id,
        class_label=str(class_label),
        confidence=float(confidence),
        image_coordinate_system=str(image_coordinate_system),
        bbox_xyxy=bbox_xyxy,
        mask_reference=mask_reference,
        is_synthetic=bool(is_synthetic),
        notes=tuple(notes) if notes else (),
    )


def detection_reference_to_dict(detection: Detection2DReference) -> Dict[str, Any]:
    if not isinstance(detection, Detection2DReference):
        raise DetectionReferenceError(f"Expected a Detection2DReference, got {type(detection).__name__}")
    return {
        "frame_id": detection.frame_id,
        "class_label": detection.class_label,
        "confidence": detection.confidence,
        "image_coordinate_system": detection.image_coordinate_system,
        "bbox_xyxy": list(detection.bbox_xyxy) if detection.bbox_xyxy is not None else None,
        "mask_reference": detection.mask_reference,
        "is_synthetic": detection.is_synthetic,
        "notes": list(detection.notes),
    }
