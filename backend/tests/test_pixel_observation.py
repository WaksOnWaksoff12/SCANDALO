"""Tests for observations.pixel_observation.

All fixtures are synthetic; no real scan data is read here.
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from observations.pixel_observation import (  # noqa: E402
    ObservationStatus,
    observe_pixel,
    pixel_observation_to_dict,
)
from observations.registered_frame import (  # noqa: E402
    CalibrationStatus,
    DEFAULT_COORDINATE_FRAME,
    build_registered_frame,
)

IDENTITY_POSE = np.eye(4)


def _fully_usable_frame(**overrides):
    kwargs = dict(
        frame_id=1,
        timestamp=1000.0,
        source_session_id="NEED NI WAKS",
        rgb_width=720, rgb_height=960,
        depth_width=192, depth_height=256,
        depth_correspondence_method="per-axis intrinsics scaling, empirically validated",
        depth_correspondence_verified=True,
        rgb_fx=671.7, rgb_fy=671.7, rgb_cx=363.0, rgb_cy=481.6,
        calibration_status=CalibrationStatus.VERIFIED_OFFICIAL_EXPORT,
        camera_world_pose=IDENTITY_POSE,
        pose_source="rtabmap-export --poses_camera --opt 2",
    )
    kwargs.update(overrides)
    return build_registered_frame(**kwargs)


class TestObservePixelValidCase(unittest.TestCase):
    def test_known_mathematical_fixture(self):
        # cx=cy=0 at depth resolution, so pick a frame whose RGB and depth
        # resolutions are equal (ratio 1) to make the expected point exact
        # and easy to verify by hand: fx=fy=1, cx=cy=0, depth=2000mm,
        # pixel (5, 3) -> camera point (10, 6, 2); identity pose -> same.
        frame = _fully_usable_frame(
            rgb_width=10, rgb_height=10, depth_width=10, depth_height=10,
            rgb_fx=1.0, rgb_fy=1.0, rgb_cx=0.0, rgb_cy=0.0,
        )
        observation = observe_pixel(frame, pixel_u=5.0, pixel_v=3.0, depth_value_mm=2000.0)
        self.assertEqual(observation.status, ObservationStatus.VALID)
        self.assertEqual(observation.point_xyz, (10.0, 6.0, 2.0))
        self.assertEqual(observation.coordinate_frame, DEFAULT_COORDINATE_FRAME)
        self.assertEqual(observation.provenance["source_session_id"], "NEED NI WAKS")

    def test_rgb_depth_resolution_scaling_matches_real_scan_ratio(self):
        # Actual NEED NI WAKS.db resolutions: RGB 720x960, depth 192x256
        # (ratio 3.75, not an integer). Verify the scaled result equals
        # what scale_intrinsics_to_depth_resolution would give directly.
        frame = _fully_usable_frame()
        observation = observe_pixel(frame, pixel_u=96.0, pixel_v=128.0, depth_value_mm=1000.0)
        self.assertEqual(observation.status, ObservationStatus.VALID)

        ratio = 192 / 720
        expected_fx = 671.7 * ratio
        expected_cx = 363.0 * ratio
        expected_cy = 481.6 * ratio
        expected_x = (96.0 - expected_cx) * 1.0 / expected_fx
        expected_y = (128.0 - expected_cy) * 1.0 / expected_fx  # fx==fy here
        self.assertAlmostEqual(observation.point_xyz[0], expected_x, places=6)
        self.assertAlmostEqual(observation.point_xyz[1], expected_y, places=6)
        self.assertAlmostEqual(observation.point_xyz[2], 1.0, places=6)


class TestObservePixelFailureStatuses(unittest.TestCase):
    def test_frame_id_mismatch_returns_unmatched_frame(self):
        frame = _fully_usable_frame(frame_id=42)
        observation = observe_pixel(frame, 1.0, 1.0, 1000.0, expected_frame_id=99)
        self.assertEqual(observation.status, ObservationStatus.UNMATCHED_FRAME)
        self.assertIsNone(observation.point_xyz)

    def test_unsupported_coordinate_convention(self):
        frame = _fully_usable_frame(coordinate_frame="base_link frame, local_transform not resolved")
        observation = observe_pixel(frame, 1.0, 1.0, 1000.0)
        self.assertEqual(observation.status, ObservationStatus.UNSUPPORTED_CONVENTION)

    def test_missing_calibration_status(self):
        frame = _fully_usable_frame(calibration_status=CalibrationStatus.MISSING)
        observation = observe_pixel(frame, 1.0, 1.0, 1000.0)
        self.assertEqual(observation.status, ObservationStatus.MISSING_CALIBRATION)

    def test_incorrect_intrinsics_zero_focal_length(self):
        frame = _fully_usable_frame(rgb_fx=0.0)
        observation = observe_pixel(frame, 1.0, 1.0, 1000.0)
        self.assertEqual(observation.status, ObservationStatus.MISSING_CALIBRATION)

    def test_missing_rgb_dimensions(self):
        frame = _fully_usable_frame(rgb_width=None)
        observation = observe_pixel(frame, 1.0, 1.0, 1000.0)
        self.assertEqual(observation.status, ObservationStatus.MISSING_CALIBRATION)

    def test_missing_pose(self):
        frame = _fully_usable_frame(camera_world_pose=None)
        observation = observe_pixel(frame, 1.0, 1.0, 1000.0)
        self.assertEqual(observation.status, ObservationStatus.MISSING_POSE)

    def test_zero_depth_is_no_depth(self):
        frame = _fully_usable_frame()
        observation = observe_pixel(frame, 1.0, 1.0, 0.0)
        self.assertEqual(observation.status, ObservationStatus.NO_DEPTH)

    def test_negative_depth_is_no_depth(self):
        frame = _fully_usable_frame()
        observation = observe_pixel(frame, 1.0, 1.0, -5.0)
        self.assertEqual(observation.status, ObservationStatus.NO_DEPTH)

    def test_none_depth_is_no_depth(self):
        frame = _fully_usable_frame()
        observation = observe_pixel(frame, 1.0, 1.0, None)
        self.assertEqual(observation.status, ObservationStatus.NO_DEPTH)

    def test_nan_depth_is_no_depth(self):
        frame = _fully_usable_frame()
        observation = observe_pixel(frame, 1.0, 1.0, float("nan"))
        self.assertEqual(observation.status, ObservationStatus.NO_DEPTH)

    def test_nonfinite_pixel_coordinate_is_invalid_pixel(self):
        frame = _fully_usable_frame()
        observation = observe_pixel(frame, float("nan"), 1.0, 1000.0)
        self.assertEqual(observation.status, ObservationStatus.INVALID_PIXEL)

    def test_depth_exceeding_caller_supplied_max_is_no_depth(self):
        # Real-data audit finding (docs/virgin9_geometric_integration.md):
        # some pixels carry depth values far outside this scan's plausible
        # range (e.g. 16000mm inside a small interior scan). No default
        # threshold is assumed; the caller must opt in explicitly.
        frame = _fully_usable_frame()
        observation = observe_pixel(frame, 1.0, 1.0, 16000.0, max_depth_mm=4000.0)
        self.assertEqual(observation.status, ObservationStatus.NO_DEPTH)

    def test_depth_within_caller_supplied_max_is_still_valid(self):
        frame = _fully_usable_frame()
        observation = observe_pixel(frame, 1.0, 1.0, 1000.0, max_depth_mm=4000.0)
        self.assertEqual(observation.status, ObservationStatus.VALID)

    def test_no_max_depth_means_no_filtering(self):
        # With no max_depth_mm configured, an implausibly large but
        # structurally valid depth reading is not just "not rejected" --
        # it produces a real, correctly computed 3D point at that depth,
        # not a silently truncated or substituted value.
        frame = _fully_usable_frame()
        observation = observe_pixel(frame, 1.0, 1.0, 16000.0)
        self.assertEqual(observation.status, ObservationStatus.VALID)
        self.assertIsNotNone(observation.point_xyz)
        self.assertAlmostEqual(observation.point_xyz[2], 16.0, places=6)

    def test_valid_distance_far_above_4000mm_without_threshold(self):
        # Mirrors the real audit finding directly: node 437's worst-case
        # pixel had depth=16078mm. With no max_depth_mm set, this must
        # remain VALID and produce a real point, not be silently dropped.
        frame = _fully_usable_frame()
        observation = observe_pixel(frame, 50.0, 60.0, 16078.0)
        self.assertEqual(observation.status, ObservationStatus.VALID)
        self.assertAlmostEqual(observation.point_xyz[2], 16.078, places=6)

    def test_pixel_outside_depth_image_is_invalid_pixel(self):
        frame = _fully_usable_frame()  # depth is 192x256
        observation = observe_pixel(frame, 300.0, 1.0, 1000.0)
        self.assertEqual(observation.status, ObservationStatus.INVALID_PIXEL)

    def test_negative_pixel_is_invalid_pixel(self):
        frame = _fully_usable_frame()
        observation = observe_pixel(frame, -1.0, 1.0, 1000.0)
        self.assertEqual(observation.status, ObservationStatus.INVALID_PIXEL)

    def test_non_registered_frame_raises_type_error(self):
        with self.assertRaises(TypeError):
            observe_pixel("not a frame", 1.0, 1.0, 1000.0)


class TestPixelObservationToDict(unittest.TestCase):
    def test_valid_observation_round_trips(self):
        frame = _fully_usable_frame()
        observation = observe_pixel(frame, 96.0, 128.0, 1000.0)
        data = pixel_observation_to_dict(observation)
        self.assertEqual(data["status"], "valid")
        self.assertEqual(data["pixel"], [96.0, 128.0])
        self.assertIsInstance(data["point_xyz"], list)

    def test_failure_observation_has_null_point(self):
        frame = _fully_usable_frame(camera_world_pose=None)
        observation = observe_pixel(frame, 1.0, 1.0, 1000.0)
        data = pixel_observation_to_dict(observation)
        self.assertEqual(data["status"], "missing_pose")
        self.assertIsNone(data["point_xyz"])

    def test_rejects_non_observation(self):
        with self.assertRaises(TypeError):
            pixel_observation_to_dict("not an observation")


class TestMultiScanReusability(unittest.TestCase):
    """Proves RegisteredFrame/observe_pixel are generic across distinct
    structures and construction stages, not tied to any one scan's
    shape. Uses two deliberately differently-shaped synthetic scans
    (different resolutions, intrinsics, and pose) -- never a real
    scan's name -- rather than two variations of the same fixture."""

    def test_two_independent_scans_each_observe_correctly(self):
        scan_one = build_registered_frame(
            frame_id=10, timestamp=1.0, source_session_id="synthetic_scan_one",
            scan_id="structure_one",
            rgb_width=640, rgb_height=480, depth_width=320, depth_height=240,
            rgb_fx=500.0, rgb_fy=500.0, rgb_cx=320.0, rgb_cy=240.0,
            calibration_status=CalibrationStatus.VERIFIED_OFFICIAL_EXPORT,
            camera_world_pose=IDENTITY_POSE,
        )
        scan_two = build_registered_frame(
            frame_id=99, timestamp=2.0, source_session_id="synthetic_scan_two",
            scan_id="structure_two",
            rgb_width=1280, rgb_height=720, depth_width=256, depth_height=144,
            rgb_fx=900.0, rgb_fy=900.0, rgb_cx=640.0, rgb_cy=360.0,
            calibration_status=CalibrationStatus.VERIFIED_OFFICIAL_EXPORT,
            camera_world_pose=np.eye(4),
        )

        obs_one = observe_pixel(scan_one, 40.0, 30.0, 2000.0)
        obs_two = observe_pixel(scan_two, 32.0, 18.0, 3000.0)

        self.assertEqual(obs_one.status, ObservationStatus.VALID)
        self.assertEqual(obs_two.status, ObservationStatus.VALID)
        self.assertEqual(obs_one.provenance["scan_id"], "structure_one")
        self.assertEqual(obs_two.provenance["scan_id"], "structure_two")
        # Different intrinsics/resolutions must genuinely produce
        # different geometry, not a value baked in for one specific scan.
        self.assertNotAlmostEqual(obs_one.point_xyz[0], obs_two.point_xyz[0], places=3)

    def test_project_mismatch_between_two_scans_fails_safely(self):
        from observations.registered_frame import require_consistent_scan, RegisteredFrameError

        scan_one = build_registered_frame(
            frame_id=1, timestamp=1.0, source_session_id="synthetic_scan_one", scan_id="structure_one",
        )
        scan_two = build_registered_frame(
            frame_id=1, timestamp=1.0, source_session_id="synthetic_scan_two", scan_id="structure_two",
        )
        with self.assertRaises(RegisteredFrameError):
            require_consistent_scan([scan_one, scan_two])

    def test_frame_mismatch_fails_safely_not_silently(self):
        scan = build_registered_frame(
            frame_id=5, timestamp=1.0, source_session_id="synthetic_scan_one",
            rgb_width=640, rgb_height=480, rgb_fx=500.0, rgb_fy=500.0, rgb_cx=320.0, rgb_cy=240.0,
            calibration_status=CalibrationStatus.VERIFIED_OFFICIAL_EXPORT,
            camera_world_pose=IDENTITY_POSE,
        )
        # A frame-id mismatch must return an explicit failure status, never
        # a point computed against the wrong frame.
        observation = observe_pixel(scan, 1.0, 1.0, 1000.0, expected_frame_id=6)
        self.assertEqual(observation.status, ObservationStatus.UNMATCHED_FRAME)
        self.assertIsNone(observation.point_xyz)


if __name__ == "__main__":
    unittest.main()
