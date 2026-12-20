"""Per-session grouping and metadata for dataset images.

Virgin 7, Stage B. A "session" is one RTAB-Map scanning pass of one
physical structure (or a contiguous portion of one) -- the unit
ai.dataset_split's leakage-safe splitting assigns as a whole, never a
single image, because frames from one session are highly correlated
(adjacent video-rate views of the same surfaces).

SessionMetadata records what source data is actually available for a
session. Per the project owner's explicit Virgin 7 instruction
("do not assume database contents are complete until inspected"),
availability is a tri-state (True / False / None), where None means
"not yet inspected" -- never defaulted to True just because a session
directory exists.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple, Union

from ai.dataset_manifest import DatasetManifest


@dataclass(frozen=True)
class SessionSummary:
    session_id: str
    image_count: int
    images_with_label_path: int
    images_without_label_path: int

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "image_count": self.image_count,
            "images_with_label_path": self.images_with_label_path,
            "images_without_label_path": self.images_without_label_path,
        }


def summarize_sessions(manifest: DatasetManifest) -> Tuple[SessionSummary, ...]:
    """Group `manifest`'s images by session_id and count labeled/unlabeled
    images per session. Deterministic: sessions are returned sorted by
    session_id, regardless of the manifest's own image order."""
    counts: Dict[str, Dict[str, int]] = {}
    for img in manifest.images:
        bucket = counts.setdefault(img.session_id, {"total": 0, "with_label": 0, "without_label": 0})
        bucket["total"] += 1
        if img.label_path is not None:
            bucket["with_label"] += 1
        else:
            bucket["without_label"] += 1

    return tuple(
        SessionSummary(
            session_id=session_id,
            image_count=bucket["total"],
            images_with_label_path=bucket["with_label"],
            images_without_label_path=bucket["without_label"],
        )
        for session_id, bucket in sorted(counts.items())
    )


class SessionMetadataError(Exception):
    """Raised when session metadata cannot be safely built, loaded, or written."""


@dataclass(frozen=True)
class SessionMetadata:
    """What is actually known about one scanning session's source data.

    `has_raw_db`, `has_rgb_frames`, `has_depth_maps`,
    `has_camera_intrinsics`, and `has_camera_poses` are each
    Optional[bool]: None means "not yet inspected" and is the required
    default -- set a field to True or False only once someone has
    actually looked (e.g. opened the RTAB-Map .db and confirmed what it
    contains), never assumed from a session merely existing.

    `structure_id` identifies which *physical structure* (building) this
    session scanned. It is Optional[str] for the same reason the above
    fields are tri-state: None means "not yet determined", never assumed.
    Two sessions sharing the same non-None `structure_id` are known to be
    the same physical structure; ai.dataset_split.plan_leakage_safe_split
    uses this (via build_structure_map below) to keep them in the same
    train/val/test split, closing the leakage gap that session-level-only
    splitting cannot close on its own.
    """

    session_id: str
    source_description: str
    structure_id: Optional[str] = None
    acquisition_date: Optional[str] = None
    has_raw_db: Optional[bool] = None
    has_rgb_frames: Optional[bool] = None
    has_depth_maps: Optional[bool] = None
    has_camera_intrinsics: Optional[bool] = None
    has_camera_poses: Optional[bool] = None
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "source_description": self.source_description,
            "structure_id": self.structure_id,
            "acquisition_date": self.acquisition_date,
            "has_raw_db": self.has_raw_db,
            "has_rgb_frames": self.has_rgb_frames,
            "has_depth_maps": self.has_depth_maps,
            "has_camera_intrinsics": self.has_camera_intrinsics,
            "has_camera_poses": self.has_camera_poses,
            "notes": self.notes,
        }

    @staticmethod
    def from_dict(data: dict) -> "SessionMetadata":
        try:
            return SessionMetadata(
                session_id=str(data["session_id"]),
                source_description=str(data["source_description"]),
                structure_id=data.get("structure_id"),
                acquisition_date=data.get("acquisition_date"),
                has_raw_db=data.get("has_raw_db"),
                has_rgb_frames=data.get("has_rgb_frames"),
                has_depth_maps=data.get("has_depth_maps"),
                has_camera_intrinsics=data.get("has_camera_intrinsics"),
                has_camera_poses=data.get("has_camera_poses"),
                notes=str(data.get("notes", "")),
            )
        except KeyError as exc:
            raise SessionMetadataError(f"Session metadata missing required field: {exc}") from exc


def build_structure_map(session_metadata: Sequence[SessionMetadata]) -> Dict[str, str]:
    """Build a session_id -> structure_id map from `session_metadata`, for
    use as ai.dataset_split.plan_leakage_safe_split's `structure_map`
    argument.

    A session whose `structure_id` is None (unknown) is simply omitted
    from the returned map -- plan_leakage_safe_split treats an absent
    entry as "identity unknown", never as "confirmed to be its own
    separate structure".

    Raises SessionMetadataError if two records for the same session_id
    disagree about structure_id (two different non-None values). That is
    a data-integrity bug in the metadata itself and is never silently
    resolved one way.
    """
    resolved: Dict[str, str] = {}
    for meta in session_metadata:
        if not meta.structure_id:
            continue
        existing = resolved.get(meta.session_id)
        if existing is not None and existing != meta.structure_id:
            raise SessionMetadataError(
                f"Conflicting structure_id for session {meta.session_id!r}: "
                f"{existing!r} vs {meta.structure_id!r}."
            )
        resolved[meta.session_id] = meta.structure_id
    return resolved


def write_session_metadata(metadata: SessionMetadata, destination: Union[str, Path], overwrite: bool = False) -> Path:
    destination = Path(destination)
    if destination.exists() and destination.is_dir():
        raise SessionMetadataError(f"Destination is a directory, not a file: {destination}")
    if destination.exists() and not overwrite:
        raise SessionMetadataError(
            f"Session metadata already exists at {destination}. Pass overwrite=True to replace it."
        )
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with open(destination, "w", encoding="utf-8") as f:
            json.dump(metadata.to_dict(), f, indent=2)
    except OSError as exc:
        raise SessionMetadataError(f"Could not write session metadata to {destination}: {exc}") from exc
    return destination


def load_session_metadata(path: Union[str, Path]) -> SessionMetadata:
    path = Path(path)
    if not path.exists():
        raise SessionMetadataError(f"Session metadata file does not exist: {path}")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise SessionMetadataError(f"Could not read session metadata {path}: {exc}") from exc
    return SessionMetadata.from_dict(data)
