"""Dataset manifest model and structural validation for YOLO-style training data.

Virgin 7, Stage B. A "manifest" is a flat, explicit list of
(image, label, session) entries describing a YOLO object-detection
dataset -- deliberately independent of any particular directory
convention, so the same manifest can describe data scattered across
multiple scan sessions without requiring they share one folder layout.

This module never reads image pixel data (no Pillow/OpenCV dependency)
and never trains or evaluates anything -- it only checks that what the
manifest claims to exist actually exists and is structurally sane:
every referenced file is present, no two entries silently point at
byte-identical image content under different paths, and no image path
is listed twice. Annotation *content* (box values, class ids) is
validated separately by annotation_validation.py.

Per CLAUDE.md section 9's dependency rule, this module intentionally
uses only the Python standard library.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union


class DatasetManifestError(Exception):
    """Raised when a dataset manifest cannot be safely built, loaded, or written."""


@dataclass(frozen=True)
class DatasetImage:
    """One image entry in a dataset manifest.

    `image_path` and `label_path` are stored as forward-slash-normalized
    strings *relative to a dataset root*, supplied separately wherever
    validation happens -- never resolved or made absolute here, so a
    manifest stays portable across machines.

    `label_path` is None when no label file is recorded for this image
    (e.g. not yet annotated). This is flagged, not silently treated as a
    "background image with zero objects" -- a background image still
    has an (empty) label file; a missing label_path means annotation
    has not happened at all.
    """

    image_path: str
    session_id: str
    label_path: Optional[str] = None
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "image_path": self.image_path,
            "session_id": self.session_id,
            "label_path": self.label_path,
            "notes": self.notes,
        }

    @staticmethod
    def from_dict(data: dict) -> "DatasetImage":
        try:
            return DatasetImage(
                image_path=_normalize(data["image_path"]),
                session_id=str(data["session_id"]),
                label_path=_normalize(data["label_path"]) if data.get("label_path") else None,
                notes=str(data.get("notes", "")),
            )
        except KeyError as exc:
            raise DatasetManifestError(f"Dataset image entry missing required field: {exc}") from exc


@dataclass(frozen=True)
class DatasetManifest:
    """An explicit list of DatasetImage entries plus free-form notes.

    Does not store an absolute dataset root -- validate_manifest() takes
    the root to check against explicitly, so a manifest's own JSON never
    has to be rewritten when the dataset is moved to a different machine
    or directory.
    """

    images: Tuple[DatasetImage, ...]
    notes: str = ""

    def to_dict(self) -> dict:
        return {"images": [img.to_dict() for img in self.images], "notes": self.notes}

    @staticmethod
    def from_dict(data: dict) -> "DatasetManifest":
        images = tuple(DatasetImage.from_dict(d) for d in data.get("images", []))
        return DatasetManifest(images=images, notes=str(data.get("notes", "")))


def new_manifest(images: Sequence[DatasetImage], notes: str = "") -> DatasetManifest:
    return DatasetManifest(images=tuple(images), notes=notes)


def load_manifest(path: Union[str, Path]) -> DatasetManifest:
    path = Path(path)
    if not path.exists():
        raise DatasetManifestError(f"Manifest file does not exist: {path}")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise DatasetManifestError(f"Could not read manifest {path}: {exc}") from exc
    return DatasetManifest.from_dict(data)


def write_manifest(manifest: DatasetManifest, destination: Union[str, Path], overwrite: bool = False) -> Path:
    """Write `manifest` as a JSON file to `destination`.

    Mirrors the project's standing report-writing conventions
    (geometry.report, geometry.preprocessing_report, ...): refuses to
    overwrite an existing destination without `overwrite=True`, refuses
    a destination that is a directory, and additionally refuses outright
    any destination under a datasets/sessions/-shaped path -- a manifest
    is generated output, not raw session data, and has no legitimate
    reason to live alongside it.
    """
    destination = Path(destination)

    if is_inside_raw_sessions_dir(destination):
        raise DatasetManifestError(
            f"Refusing to write a manifest into a raw sessions directory: {destination}. "
            "Manifests belong under datasets/manifests/, never alongside raw session data."
        )
    if destination.exists() and destination.is_dir():
        raise DatasetManifestError(f"Destination is a directory, not a file: {destination}")
    if destination.exists() and not overwrite:
        raise DatasetManifestError(
            f"Manifest already exists at {destination}. Pass overwrite=True to replace it."
        )

    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise DatasetManifestError(f"Could not create manifest directory {destination.parent}: {exc}") from exc

    try:
        with open(destination, "w", encoding="utf-8") as f:
            json.dump(manifest.to_dict(), f, indent=2)
    except OSError as exc:
        raise DatasetManifestError(f"Could not write manifest to {destination}: {exc}") from exc

    return destination


def is_inside_raw_sessions_dir(path: Union[str, Path]) -> bool:
    """True if `path` has a 'datasets' component immediately followed by
    a 'sessions' component (case-insensitive) -- i.e. it looks like
    .../datasets/sessions/.... Mirrors geometry.point_cloud_writer's
    is_inside_original_scans_dir: a heuristic on path component names
    only, not any particular project root, shared so every writer in
    this new package refuses to put generated output where raw source
    data lives."""
    parts = Path(path).parts
    return any(
        parts[i].lower() == "datasets" and parts[i + 1].lower() == "sessions"
        for i in range(len(parts) - 1)
    )


@dataclass
class ManifestValidationResult:
    missing_image_files: List[str] = field(default_factory=list)
    missing_label_files: List[str] = field(default_factory=list)
    duplicate_image_paths: List[str] = field(default_factory=list)
    duplicate_image_content: List[Dict[str, object]] = field(default_factory=list)
    images_without_label_path: List[str] = field(default_factory=list)
    session_ids: List[str] = field(default_factory=list)
    image_count: int = 0

    @property
    def is_clean(self) -> bool:
        return not (
            self.missing_image_files
            or self.missing_label_files
            or self.duplicate_image_paths
            or self.duplicate_image_content
        )

    def to_dict(self) -> dict:
        return {
            "missing_image_files": list(self.missing_image_files),
            "missing_label_files": list(self.missing_label_files),
            "duplicate_image_paths": list(self.duplicate_image_paths),
            "duplicate_image_content": [dict(d) for d in self.duplicate_image_content],
            "images_without_label_path": list(self.images_without_label_path),
            "session_ids": list(self.session_ids),
            "image_count": self.image_count,
            "is_clean": self.is_clean,
        }


def validate_manifest(manifest: DatasetManifest, dataset_root: Union[str, Path]) -> ManifestValidationResult:
    """Check manifest structure against what is actually on disk under `dataset_root`.

    Never raises on a "dirty" manifest (a missing file, a duplicate,
    etc.) -- every problem found is collected and returned, so one bad
    entry never hides every other finding. Raises DatasetManifestError
    only for a structural impossibility (dataset_root itself does not
    exist).

    Duplicate *image content* is detected by hashing each existing
    image file's bytes (SHA-256, same technique Virgin 6's
    dimension_candidate_report.py uses for artifact provenance) -- this
    catches the same photo saved twice under two different names/paths,
    which a path-only check would miss.
    """
    dataset_root = Path(dataset_root)
    if not dataset_root.exists():
        raise DatasetManifestError(f"Dataset root does not exist: {dataset_root}")

    result = ManifestValidationResult(image_count=len(manifest.images))

    seen_image_paths: Dict[str, int] = {}
    hashes_by_image_path: Dict[str, str] = {}
    session_ids = set()

    for img in manifest.images:
        session_ids.add(img.session_id)
        seen_image_paths[img.image_path] = seen_image_paths.get(img.image_path, 0) + 1

        image_full_path = dataset_root / img.image_path
        if not image_full_path.is_file():
            result.missing_image_files.append(img.image_path)
        else:
            hashes_by_image_path[img.image_path] = _hash_file(image_full_path)

        if img.label_path is None:
            result.images_without_label_path.append(img.image_path)
        else:
            label_full_path = dataset_root / img.label_path
            if not label_full_path.is_file():
                result.missing_label_files.append(img.label_path)

    result.duplicate_image_paths = sorted(p for p, count in seen_image_paths.items() if count > 1)

    hash_groups: Dict[str, List[str]] = {}
    for image_path, digest in hashes_by_image_path.items():
        hash_groups.setdefault(digest, []).append(image_path)
    for digest, paths in hash_groups.items():
        if len(paths) > 1:
            result.duplicate_image_content.append({"sha256": digest, "image_paths": sorted(paths)})

    result.session_ids = sorted(session_ids)
    return result


def _hash_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize(path_str: str) -> str:
    return str(path_str).replace("\\", "/")
