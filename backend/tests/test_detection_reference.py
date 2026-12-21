"""Tests for observations.detection_reference.

All fixtures are synthetic; this module ships no real model output.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from observations.detection_reference import (  # noqa: E402
    DetectionReferenceError,
    build_detection_reference,
    detection_reference_to_dict,
)


class TestBuildDetectionReference(unittest.TestCase):
    def test_valid_bbox_detection(self):
        detection = build_detection_reference(
            frame_id=1,
            class_label="wall",
            confidence=0.87,
            image_coordinate_system="original RGB pixel space, 720x960, origin top-left",
            bbox_xyxy=(10.0, 20.0, 100.0, 200.0),
        )
        self.assertEqual(detection.class_label, "wall")
        self.assertTrue(detection.is_synthetic)

    def test_valid_mask_detection(self):
        detection = build_detection_reference(
            frame_id=1,
            class_label="door",
            confidence=0.5,
            image_coordinate_system="original RGB pixel space, 720x960, origin top-left",
            mask_reference="masks/frame_1_door.png",
        )
        self.assertEqual(detection.mask_reference, "masks/frame_1_door.png")
        self.assertIsNone(detection.bbox_xyxy)

    def test_both_bbox_and_mask_rejected(self):
        with self.assertRaises(DetectionReferenceError):
            build_detection_reference(
                frame_id=1, class_label="wall", confidence=0.5,
                image_coordinate_system="rgb",
                bbox_xyxy=(0.0, 0.0, 1.0, 1.0), mask_reference="m.png",
            )

    def test_neither_bbox_nor_mask_rejected(self):
        with self.assertRaises(DetectionReferenceError):
            build_detection_reference(
                frame_id=1, class_label="wall", confidence=0.5,
                image_coordinate_system="rgb",
            )

    def test_empty_class_label_rejected(self):
        with self.assertRaises(DetectionReferenceError):
            build_detection_reference(
                frame_id=1, class_label="", confidence=0.5,
                image_coordinate_system="rgb", bbox_xyxy=(0.0, 0.0, 1.0, 1.0),
            )

    def test_confidence_out_of_range_rejected(self):
        with self.assertRaises(DetectionReferenceError):
            build_detection_reference(
                frame_id=1, class_label="wall", confidence=1.5,
                image_coordinate_system="rgb", bbox_xyxy=(0.0, 0.0, 1.0, 1.0),
            )

    def test_nonfinite_confidence_rejected(self):
        with self.assertRaises(DetectionReferenceError):
            build_detection_reference(
                frame_id=1, class_label="wall", confidence=float("nan"),
                image_coordinate_system="rgb", bbox_xyxy=(0.0, 0.0, 1.0, 1.0),
            )

    def test_empty_image_coordinate_system_rejected(self):
        with self.assertRaises(DetectionReferenceError):
            build_detection_reference(
                frame_id=1, class_label="wall", confidence=0.5,
                image_coordinate_system="", bbox_xyxy=(0.0, 0.0, 1.0, 1.0),
            )

    def test_degenerate_bbox_rejected(self):
        with self.assertRaises(DetectionReferenceError):
            build_detection_reference(
                frame_id=1, class_label="wall", confidence=0.5,
                image_coordinate_system="rgb", bbox_xyxy=(10.0, 10.0, 10.0, 20.0),
            )

    def test_nonfinite_bbox_component_rejected(self):
        with self.assertRaises(DetectionReferenceError):
            build_detection_reference(
                frame_id=1, class_label="wall", confidence=0.5,
                image_coordinate_system="rgb", bbox_xyxy=(0.0, 0.0, float("nan"), 1.0),
            )

    def test_empty_mask_reference_rejected(self):
        with self.assertRaises(DetectionReferenceError):
            build_detection_reference(
                frame_id=1, class_label="wall", confidence=0.5,
                image_coordinate_system="rgb", mask_reference="",
            )


class TestDetectionReferenceToDict(unittest.TestCase):
    def test_round_trips(self):
        detection = build_detection_reference(
            frame_id=1, class_label="wall", confidence=0.87,
            image_coordinate_system="rgb", bbox_xyxy=(10.0, 20.0, 100.0, 200.0),
        )
        data = detection_reference_to_dict(detection)
        self.assertEqual(data["class_label"], "wall")
        self.assertEqual(data["bbox_xyxy"], [10.0, 20.0, 100.0, 200.0])
        self.assertIsNone(data["mask_reference"])

    def test_rejects_non_detection(self):
        with self.assertRaises(DetectionReferenceError):
            detection_reference_to_dict("not a detection")


if __name__ == "__main__":
    unittest.main()
