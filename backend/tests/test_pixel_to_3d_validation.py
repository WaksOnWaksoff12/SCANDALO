"""Synthetic tests for backend/experiments/pixel_to_3d_validation.py.

All fixtures here are synthetic numbers chosen to make the expected
result easy to verify by hand; none of this reads real scan data.
"""
import math
import sys
import unittest
from pathlib import Path

import numpy as np

# backend/tests/ -> add backend/ to sys.path so `experiments` is importable
# without needing the project installed as a package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from experiments.pixel_to_3d_validation import (  # noqa: E402
    camera_pixel_to_world_point,
    project_depth_pixel_to_camera_frame,
    pose_to_transform_matrix,
    quaternion_to_rotation_matrix,
    require_matching_frame_ids,
    scale_intrinsics_to_depth_resolution,
    transform_point,
)


class TestProjectDepthPixelToCameraFrame(unittest.TestCase):
    def test_known_pinhole_values(self):
        # cx=0, cy=0, fx=1, fy=1 -> x=u*depth_m, y=v*depth_m, z=depth_m
        point = project_depth_pixel_to_camera_frame(
            depth_value_mm=2000.0, u=5.0, v=3.0, fx=1.0, fy=1.0, cx=0.0, cy=0.0
        )
        self.assertEqual(point, (10.0, 6.0, 2.0))

    def test_principal_point_offset(self):
        point = project_depth_pixel_to_camera_frame(
            depth_value_mm=1000.0, u=10.0, v=10.0, fx=2.0, fy=2.0, cx=10.0, cy=10.0
        )
        # pixel is exactly at the principal point -> x=y=0, z=1.0m
        self.assertEqual(point, (0.0, 0.0, 1.0))

    def test_zero_depth_is_invalid(self):
        self.assertIsNone(
            project_depth_pixel_to_camera_frame(0.0, 1.0, 1.0, 1.0, 1.0, 0.0, 0.0)
        )

    def test_negative_depth_is_invalid(self):
        self.assertIsNone(
            project_depth_pixel_to_camera_frame(-5.0, 1.0, 1.0, 1.0, 1.0, 0.0, 0.0)
        )

    def test_none_depth_is_invalid(self):
        self.assertIsNone(
            project_depth_pixel_to_camera_frame(None, 1.0, 1.0, 1.0, 1.0, 0.0, 0.0)
        )

    def test_nan_depth_is_invalid(self):
        self.assertIsNone(
            project_depth_pixel_to_camera_frame(float("nan"), 1.0, 1.0, 1.0, 1.0, 0.0, 0.0)
        )

    def test_infinite_depth_is_invalid(self):
        self.assertIsNone(
            project_depth_pixel_to_camera_frame(float("inf"), 1.0, 1.0, 1.0, 1.0, 0.0, 0.0)
        )

    def test_nonfinite_pixel_coordinate_raises(self):
        with self.assertRaises(ValueError):
            project_depth_pixel_to_camera_frame(1000.0, float("nan"), 1.0, 1.0, 1.0, 0.0, 0.0)

    def test_zero_focal_length_raises(self):
        with self.assertRaises(ValueError):
            project_depth_pixel_to_camera_frame(1000.0, 1.0, 1.0, 0.0, 1.0, 0.0, 0.0)


class TestScaleIntrinsicsToDepthResolution(unittest.TestCase):
    def test_half_resolution_scales_by_half(self):
        fx, fy, cx, cy = scale_intrinsics_to_depth_resolution(
            fx=1000.0, fy=1000.0, cx=500.0, cy=400.0,
            rgb_width=1000, rgb_height=800, depth_width=500, depth_height=400,
        )
        self.assertEqual((fx, fy, cx, cy), (500.0, 500.0, 250.0, 200.0))

    def test_real_project_resolution_ratio_is_not_an_integer_fraction(self):
        # Actual NEED NI WAKS.db export resolutions: RGB 720x960, depth 192x256.
        # 720/192 = 3.75 exactly -- not an integer ratio -- so the scale factor
        # must be computed with real-valued division, not truncated.
        fx, fy, cx, cy = scale_intrinsics_to_depth_resolution(
            fx=675.0, fy=675.0, cx=363.0, cy=480.0,
            rgb_width=720, rgb_height=960, depth_width=192, depth_height=256,
        )
        ratio = 192 / 720
        self.assertAlmostEqual(fx, 675.0 * ratio)
        self.assertAlmostEqual(fy, 675.0 * ratio)
        self.assertAlmostEqual(cx, 363.0 * ratio)
        self.assertAlmostEqual(cy, 480.0 * ratio)

    def test_nonpositive_dimensions_raise(self):
        with self.assertRaises(ValueError):
            scale_intrinsics_to_depth_resolution(1.0, 1.0, 1.0, 1.0, 0, 100, 10, 10)


class TestQuaternionToRotationMatrix(unittest.TestCase):
    def test_identity_quaternion(self):
        rot = quaternion_to_rotation_matrix(0.0, 0.0, 0.0, 1.0)
        np.testing.assert_allclose(rot, np.eye(3), atol=1e-9)

    def test_90_degree_rotation_about_z(self):
        # 90 deg about Z: qx=qy=0, qz=sin(45deg), qw=cos(45deg)
        half_angle = math.pi / 4
        rot = quaternion_to_rotation_matrix(0.0, 0.0, math.sin(half_angle), math.cos(half_angle))
        # Rotating the x-axis unit vector by 90 deg about Z should give the y-axis.
        rotated = rot @ np.array([1.0, 0.0, 0.0])
        np.testing.assert_allclose(rotated, [0.0, 1.0, 0.0], atol=1e-9)

    def test_near_zero_quaternion_raises(self):
        with self.assertRaises(ValueError):
            quaternion_to_rotation_matrix(0.0, 0.0, 0.0, 0.0)

    def test_nonfinite_quaternion_raises(self):
        with self.assertRaises(ValueError):
            quaternion_to_rotation_matrix(float("nan"), 0.0, 0.0, 1.0)


class TestPoseToTransformAndApply(unittest.TestCase):
    def test_identity_pose_leaves_point_unchanged(self):
        transform = pose_to_transform_matrix(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0)
        result = transform_point((1.0, 2.0, 3.0), transform)
        self.assertEqual(result, (1.0, 2.0, 3.0))

    def test_pure_translation(self):
        transform = pose_to_transform_matrix(10.0, -5.0, 2.0, 0.0, 0.0, 0.0, 1.0)
        result = transform_point((1.0, 1.0, 1.0), transform)
        self.assertEqual(result, (11.0, -4.0, 3.0))

    def test_rotation_then_translation_order(self):
        half_angle = math.pi / 4
        transform = pose_to_transform_matrix(
            5.0, 0.0, 0.0, 0.0, 0.0, math.sin(half_angle), math.cos(half_angle)
        )
        # point (1,0,0) rotates to (0,1,0), then translates by (5,0,0)
        result = transform_point((1.0, 0.0, 0.0), transform)
        np.testing.assert_allclose(result, (5.0, 1.0, 0.0), atol=1e-9)

    def test_wrong_shape_transform_raises(self):
        with self.assertRaises(ValueError):
            transform_point((1.0, 1.0, 1.0), np.eye(3))

    def test_nonfinite_point_raises(self):
        with self.assertRaises(ValueError):
            transform_point((float("nan"), 1.0, 1.0), np.eye(4))


class TestCameraPixelToWorldPoint(unittest.TestCase):
    def test_invalid_depth_propagates_none(self):
        identity = np.eye(4)
        result = camera_pixel_to_world_point(0.0, 1.0, 1.0, 1.0, 1.0, 0.0, 0.0, identity)
        self.assertIsNone(result)

    def test_valid_depth_with_translated_pose(self):
        pose = pose_to_transform_matrix(100.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0)
        result = camera_pixel_to_world_point(
            depth_value_mm=2000.0, u=0.0, v=0.0, depth_fx=1.0, depth_fy=1.0,
            depth_cx=0.0, depth_cy=0.0, camera_world_pose=pose,
        )
        # camera-frame point is (0,0,2.0); translated by (100,0,0)
        self.assertEqual(result, (100.0, 0.0, 2.0))


class TestRequireMatchingFrameIds(unittest.TestCase):
    def test_all_matching_ids_pass_silently(self):
        require_matching_frame_ids(42, rgb_id=42, depth_id=42, pose_id=42)

    def test_single_mismatch_raises_with_detail(self):
        with self.assertRaises(ValueError) as ctx:
            require_matching_frame_ids(42, rgb_id=42, depth_id=43, pose_id=42)
        self.assertIn("depth_id=43", str(ctx.exception))
        self.assertIn("requested id=42", str(ctx.exception))

    def test_multiple_mismatches_all_reported(self):
        with self.assertRaises(ValueError) as ctx:
            require_matching_frame_ids(1, rgb_id=2, depth_id=3)
        message = str(ctx.exception)
        self.assertIn("rgb_id=2", message)
        self.assertIn("depth_id=3", message)


if __name__ == "__main__":
    unittest.main()
