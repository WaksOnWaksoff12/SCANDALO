"""Tests for observations.registered_frame.

All fixtures are synthetic; no real scan data is read here.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from observations.registered_frame import (  # noqa: E402
    CalibrationStatus,
    RegisteredFrame,
    RegisteredFrameError,
    build_registered_frame,
    build_registered_frame_from_mapping,
    registered_frame_to_dict,
    require_consistent_scan,
)

IDENTITY_POSE = np.eye(4)


def _minimal_kwargs():
    return dict(
        frame_id=1,
        timestamp=1000.0,
        source_session_id="NEED NI WAKS",
    )


class TestBuildRegisteredFrame(unittest.TestCase):
    def test_minimal_valid_frame(self):
        frame = build_registered_frame(**_minimal_kwargs())
        self.assertEqual(frame.frame_id, 1)
        self.assertEqual(frame.calibration_status, CalibrationStatus.MISSING)
        self.assertFalse(frame.has_usable_calibration())
        self.assertFalse(frame.has_usable_pose())

    def test_full_valid_frame_has_usable_calibration_and_pose(self):
        frame = build_registered_frame(
            **_minimal_kwargs(),
            map_id=0,
            scan_id="need_ni_waks",
            rgb_width=720, rgb_height=960,
            depth_width=192, depth_height=256,
            depth_correspondence_method="per-axis intrinsics scaling, empirically validated",
            depth_correspondence_verified=True,
            rgb_fx=671.7, rgb_fy=671.7, rgb_cx=363.0, rgb_cy=481.6,
            calibration_status=CalibrationStatus.VERIFIED_OFFICIAL_EXPORT,
            camera_world_pose=IDENTITY_POSE,
            pose_source="rtabmap-export --poses_camera --opt 2",
        )
        self.assertTrue(frame.has_usable_calibration())
        self.assertTrue(frame.has_usable_pose())
        self.assertTrue(frame.supports_camera_optical_world_convention())

    def test_non_int_frame_id_rejected(self):
        with self.assertRaises(RegisteredFrameError):
            build_registered_frame(frame_id="1", timestamp=1.0, source_session_id="s")

    def test_bool_frame_id_rejected(self):
        with self.assertRaises(RegisteredFrameError):
            build_registered_frame(frame_id=True, timestamp=1.0, source_session_id="s")

    def test_nonfinite_timestamp_rejected(self):
        with self.assertRaises(RegisteredFrameError):
            build_registered_frame(frame_id=1, timestamp=float("nan"), source_session_id="s")

    def test_empty_source_session_id_rejected(self):
        with self.assertRaises(RegisteredFrameError):
            build_registered_frame(frame_id=1, timestamp=1.0, source_session_id="")

    def test_scan_identity_confirmed_without_scan_id_rejected(self):
        with self.assertRaises(RegisteredFrameError):
            build_registered_frame(**_minimal_kwargs(), scan_identity_confirmed=True)

    def test_scan_identity_confirmed_with_scan_id_accepted(self):
        frame = build_registered_frame(
            **_minimal_kwargs(), scan_id="need_ni_waks", scan_identity_confirmed=True
        )
        self.assertTrue(frame.scan_identity_confirmed)

    def test_nonpositive_rgb_width_rejected(self):
        with self.assertRaises(RegisteredFrameError):
            build_registered_frame(**_minimal_kwargs(), rgb_width=0)

    def test_nonfinite_intrinsic_rejected(self):
        with self.assertRaises(RegisteredFrameError):
            build_registered_frame(**_minimal_kwargs(), rgb_fx=float("nan"))

    def test_negative_focal_length_builds_but_is_not_usable(self):
        # Negative/zero focal length is structurally finite, so it is not
        # rejected at construction time -- but has_usable_calibration()
        # must still refuse it, since a non-positive fx/fy breaks
        # project_depth_pixel_to_camera_frame's own math.
        frame = build_registered_frame(
            **_minimal_kwargs(),
            rgb_width=720, rgb_height=960,
            rgb_fx=0.0, rgb_fy=671.7, rgb_cx=363.0, rgb_cy=481.6,
            calibration_status=CalibrationStatus.PRESENT_UNVERIFIED,
        )
        self.assertFalse(frame.has_usable_calibration())

    def test_wrong_shape_pose_rejected(self):
        with self.assertRaises(RegisteredFrameError):
            build_registered_frame(**_minimal_kwargs(), camera_world_pose=np.eye(3))

    def test_nonfinite_pose_rejected(self):
        bad_pose = np.eye(4)
        bad_pose[0, 3] = float("inf")
        with self.assertRaises(RegisteredFrameError):
            build_registered_frame(**_minimal_kwargs(), camera_world_pose=bad_pose)

    def test_invalid_calibration_status_type_rejected(self):
        with self.assertRaises(RegisteredFrameError):
            build_registered_frame(**_minimal_kwargs(), calibration_status="verified")


class TestBuildRegisteredFrameFromMapping(unittest.TestCase):
    """'Multiple source structures': a dict-shaped input must produce the
    same RegisteredFrame as the keyword-argument constructor."""

    def test_mapping_matches_keyword_constructor(self):
        kwargs = dict(
            **_minimal_kwargs(),
            map_id=1,
            rgb_width=720, rgb_height=960,
            rgb_fx=671.7, rgb_fy=671.7, rgb_cx=363.0, rgb_cy=481.6,
            calibration_status=CalibrationStatus.VERIFIED_OFFICIAL_EXPORT,
            camera_world_pose=IDENTITY_POSE,
        )
        via_kwargs = build_registered_frame(**kwargs)

        mapping = dict(kwargs)
        mapping["calibration_status"] = "verified_official_export"  # string form, as JSON would carry it
        via_mapping = build_registered_frame_from_mapping(mapping)

        self.assertEqual(via_kwargs.frame_id, via_mapping.frame_id)
        self.assertEqual(via_kwargs.calibration_status, via_mapping.calibration_status)
        self.assertEqual(via_kwargs.rgb_fx, via_mapping.rgb_fx)
        np.testing.assert_array_equal(via_kwargs.camera_world_pose, via_mapping.camera_world_pose)

    def test_missing_required_key_rejected(self):
        with self.assertRaises(RegisteredFrameError):
            build_registered_frame_from_mapping({"frame_id": 1, "timestamp": 1.0})

    def test_unknown_key_rejected(self):
        mapping = dict(_minimal_kwargs())
        mapping["not_a_real_field"] = 123
        with self.assertRaises(RegisteredFrameError):
            build_registered_frame_from_mapping(mapping)

    def test_unknown_calibration_status_string_rejected(self):
        mapping = dict(_minimal_kwargs())
        mapping["calibration_status"] = "not_a_real_status"
        with self.assertRaises(RegisteredFrameError):
            build_registered_frame_from_mapping(mapping)


class TestRegisteredFrameToDict(unittest.TestCase):
    def test_round_trips_key_fields(self):
        frame = build_registered_frame(**_minimal_kwargs(), camera_world_pose=IDENTITY_POSE)
        data = registered_frame_to_dict(frame)
        self.assertEqual(data["frame_id"], 1)
        self.assertEqual(data["camera_world_pose"], IDENTITY_POSE.tolist())

    def test_rejects_non_registered_frame(self):
        with self.assertRaises(RegisteredFrameError):
            registered_frame_to_dict("not a frame")


class TestRequireConsistentScan(unittest.TestCase):
    def test_empty_list_is_fine(self):
        require_consistent_scan([])

    def test_single_frame_is_fine(self):
        require_consistent_scan([build_registered_frame(**_minimal_kwargs())])

    def test_same_scan_and_session_passes(self):
        frames = [
            build_registered_frame(frame_id=1, timestamp=1.0, source_session_id="s", scan_id="a"),
            build_registered_frame(frame_id=2, timestamp=2.0, source_session_id="s", scan_id="a"),
        ]
        require_consistent_scan(frames)

    def test_different_scan_id_raises(self):
        frames = [
            build_registered_frame(frame_id=1, timestamp=1.0, source_session_id="s", scan_id="need_ni_waks"),
            build_registered_frame(frame_id=2, timestamp=2.0, source_session_id="s", scan_id="john_rick_barracks"),
        ]
        with self.assertRaises(RegisteredFrameError):
            require_consistent_scan(frames)

    def test_different_source_session_id_raises(self):
        frames = [
            build_registered_frame(frame_id=1, timestamp=1.0, source_session_id="session_a"),
            build_registered_frame(frame_id=2, timestamp=2.0, source_session_id="session_b"),
        ]
        with self.assertRaises(RegisteredFrameError):
            require_consistent_scan(frames)


if __name__ == "__main__":
    unittest.main()
