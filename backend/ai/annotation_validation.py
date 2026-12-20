"""YOLO-format label file parsing and validation.

Virgin 7, Stage B. Validates the *content* of YOLO object-detection
label files (one .txt per image, lines of
`class_id center_x center_y width height`, all four geometry values
normalized to [0, 1] of the image's own width/height) against an
explicit, caller-supplied class list.

Deliberately does not open the corresponding image file to check pixel
dimensions -- YOLO's normalized box format does not require that, and
avoiding image decoding keeps this module dependency-free (no Pillow/
OpenCV) per CLAUDE.md section 9's install-approval rule.

A malformed line in one label file is reported as a parse error for
that file; it never stops validation of the rest of the dataset.

Per the project owner's explicit Virgin 7 decision: this module never
invents, infers, or "fixes" a label -- it only reports what is
literally written in a label file, as problems to show a human, never
as a correction applied automatically.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Sequence, Tuple, Union

# Small floating-point slack for a box edge landing at exactly 0.0/1.0
# after normalization -- not a tolerance for genuinely out-of-bounds boxes.
_COORD_EPSILON = 1e-6


class AnnotationParseError(Exception):
    """Raised internally for one malformed label line. Always caught and
    turned into a LabelFileResult.parse_errors entry by
    validate_label_file() -- never propagates out of this module's
    public validate_* functions."""


@dataclass(frozen=True)
class YoloBox:
    class_id: int
    center_x: float
    center_y: float
    width: float
    height: float


@dataclass
class LabelFileResult:
    label_path: str
    boxes: List[YoloBox] = field(default_factory=list)
    parse_errors: List[str] = field(default_factory=list)
    out_of_range_class_ids: List[int] = field(default_factory=list)
    out_of_bounds_box_lines: List[int] = field(default_factory=list)
    degenerate_box_lines: List[int] = field(default_factory=list)
    duplicate_box_lines: List[int] = field(default_factory=list)
    is_empty: bool = False

    @property
    def is_clean(self) -> bool:
        return not (
            self.parse_errors
            or self.out_of_range_class_ids
            or self.out_of_bounds_box_lines
            or self.degenerate_box_lines
            or self.duplicate_box_lines
        )

    def to_dict(self) -> dict:
        return {
            "label_path": self.label_path,
            "box_count": len(self.boxes),
            "parse_errors": list(self.parse_errors),
            "out_of_range_class_ids": list(self.out_of_range_class_ids),
            "out_of_bounds_box_lines": list(self.out_of_bounds_box_lines),
            "degenerate_box_lines": list(self.degenerate_box_lines),
            "duplicate_box_lines": list(self.duplicate_box_lines),
            "is_empty": self.is_empty,
            "is_clean": self.is_clean,
        }


@dataclass
class AnnotationValidationResult:
    file_results: List[LabelFileResult] = field(default_factory=list)
    total_boxes: int = 0
    empty_label_file_count: int = 0
    per_class_box_counts: Dict[int, int] = field(default_factory=dict)

    @property
    def is_clean(self) -> bool:
        return all(r.is_clean for r in self.file_results)

    def to_dict(self) -> dict:
        return {
            "file_results": [r.to_dict() for r in self.file_results],
            "total_boxes": self.total_boxes,
            "empty_label_file_count": self.empty_label_file_count,
            "per_class_box_counts": {str(k): v for k, v in sorted(self.per_class_box_counts.items())},
            "is_clean": self.is_clean,
        }


def parse_yolo_label_file(path: Union[str, Path]) -> List[YoloBox]:
    """Parse a YOLO label file into YoloBox entries.

    Blank lines are skipped (YOLO tools commonly tolerate a trailing
    newline). Raises AnnotationParseError on the first line that is
    neither blank nor exactly 5 whitespace-separated numeric fields.
    """
    path = Path(path)
    boxes: List[YoloBox] = []
    with open(path, "r", encoding="utf-8") as f:
        for line_number, raw_line in enumerate(f, start=1):
            line = raw_line.strip()
            if not line:
                continue
            fields = line.split()
            if len(fields) != 5:
                raise AnnotationParseError(
                    f"{path}:{line_number}: expected 5 fields (class_id cx cy w h), got {len(fields)}"
                )
            try:
                class_id = int(fields[0])
                cx, cy, w, h = (float(v) for v in fields[1:])
            except ValueError as exc:
                raise AnnotationParseError(f"{path}:{line_number}: non-numeric field: {exc}") from exc
            boxes.append(YoloBox(class_id=class_id, center_x=cx, center_y=cy, width=w, height=h))
    return boxes


def validate_label_file(path: Union[str, Path], class_names: Sequence[str]) -> LabelFileResult:
    """Parse and validate one label file against `class_names`.

    Checks performed per box: class_id is within range(len(class_names));
    width/height are strictly positive (not degenerate); the box's own
    edges (center +/- half-extent) stay within [0, 1]; the exact same
    box (class_id + rounded coordinates) does not appear twice in the
    same file. An empty file (zero boxes) is valid -- a legitimate
    "no object in this image" (background) annotation -- and is flagged
    via `is_empty`, not treated as an error.
    """
    path = Path(path)
    result = LabelFileResult(label_path=str(path).replace("\\", "/"))

    try:
        boxes = parse_yolo_label_file(path)
    except AnnotationParseError as exc:
        result.parse_errors.append(str(exc))
        return result
    except OSError as exc:
        result.parse_errors.append(f"Could not read label file: {exc}")
        return result

    result.boxes = boxes
    result.is_empty = len(boxes) == 0

    num_classes = len(class_names)
    seen_lines: Dict[Tuple[int, float, float, float, float], int] = {}

    for line_number, box in enumerate(boxes, start=1):
        if not (0 <= box.class_id < num_classes):
            result.out_of_range_class_ids.append(box.class_id)

        if box.width <= 0 or box.height <= 0:
            result.degenerate_box_lines.append(line_number)
        else:
            x_min = box.center_x - box.width / 2
            x_max = box.center_x + box.width / 2
            y_min = box.center_y - box.height / 2
            y_max = box.center_y + box.height / 2
            if (
                x_min < -_COORD_EPSILON
                or y_min < -_COORD_EPSILON
                or x_max > 1 + _COORD_EPSILON
                or y_max > 1 + _COORD_EPSILON
            ):
                result.out_of_bounds_box_lines.append(line_number)

        key = (
            box.class_id,
            round(box.center_x, 6),
            round(box.center_y, 6),
            round(box.width, 6),
            round(box.height, 6),
        )
        if key in seen_lines:
            result.duplicate_box_lines.append(line_number)
        else:
            seen_lines[key] = line_number

    return result


def validate_annotations(manifest, class_names: Sequence[str], dataset_root: Union[str, Path]) -> AnnotationValidationResult:
    """Validate every image's label file in `manifest`
    (ai.dataset_manifest.DatasetManifest).

    Images with `label_path is None`, or whose label file is missing on
    disk, are skipped here -- ai.dataset_manifest.validate_manifest()
    already reports those (images_without_label_path /
    missing_label_files); repeating that here would just be duplicate
    noise in a second report.
    """
    dataset_root = Path(dataset_root)
    result = AnnotationValidationResult()

    for img in manifest.images:
        if img.label_path is None:
            continue
        label_full_path = dataset_root / img.label_path
        if not label_full_path.is_file():
            continue

        file_result = validate_label_file(label_full_path, class_names)
        result.file_results.append(file_result)
        result.total_boxes += len(file_result.boxes)
        if file_result.is_empty:
            result.empty_label_file_count += 1
        for box in file_result.boxes:
            result.per_class_box_counts[box.class_id] = result.per_class_box_counts.get(box.class_id, 0) + 1

    return result
