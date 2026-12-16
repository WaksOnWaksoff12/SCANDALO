"""Tests for geometry.plane_classifier.

Builds DetectedPlane fixtures directly (rather than running full RANSAC
detection) so classification geometry, position, and extent evidence
can be controlled exactly. Covers: no-up-axis (always unclassified),
up-axis without scene range (always unclassified), floor/ceiling/wall
candidates with sufficient evidence, ambiguous/insufficient evidence
falling back to unclassified, oblique orientation, and sign-ambiguous
normals classifying identically to their flipped counterpart.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.multi_plane_detector import DetectedPlane  # noqa: E402
from geometry.plane_classifier import (  # noqa: E402
    PlaneClassificationError,
    compute_scene_up_axis_range,
    describe_detected_planes,
    describe_plane,
    parse_up_axis,
)


def _make_plane(points, normal, d, plane_index=0, inlier_fraction=0.5):
    points_array = np.array(points, dtype=float).reshape(-1, 3)
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(points_array)
    return DetectedPlane(
        plane_index=plane_index,
        plane_model=(float(normal[0]), float(normal[1]), float(normal[2]), float(d)),
        normal=(float(normal[0]), float(normal[1]), float(normal[2])),
        inlier_indices=list(range(len(points))),
        inlier_cloud=cloud,
        inlier_count=len(points),
        inlier_fraction_of_original=inlier_fraction,
        distance_threshold=0.02,
        ransac_n=3,
        num_iterations=1000,
    )


class TestParseUpAxis(unittest.TestCase):
    def test_canonical_strings_parse(self):
        for spec, expected in [
            ("+x", (1, 0, 0)),
            ("-x", (-1, 0, 0)),
            ("+y", (0, 1, 0)),
            ("-y", (0, -1, 0)),
            ("+z", (0, 0, 1)),
            ("-z", (0, 0, -1)),
        ]:
            up = parse_up_axis(spec)
            np.testing.assert_array_almost_equal(up.vector, expected)
            self.assertEqual(up.label, spec)

    def test_string_is_case_insensitive(self):
        up = parse_up_axis("+Z")
        np.testing.assert_array_almost_equal(up.vector, (0, 0, 1))

    def test_unknown_string_raises(self):
        with self.assertRaises(PlaneClassificationError):
            parse_up_axis("+w")

    def test_vector_is_normalized(self):
        up = parse_up_axis((0, 0, 5))
        np.testing.assert_array_almost_equal(up.vector, (0, 0, 1))

    def test_zero_vector_raises(self):
        with self.assertRaises(PlaneClassificationError):
            parse_up_axis((0, 0, 0))

    def test_wrong_length_vector_raises(self):
        with self.assertRaises(PlaneClassificationError):
            parse_up_axis((1, 0))


class TestComputeSceneUpAxisRange(unittest.TestCase):
    def test_computes_min_max_along_axis(self):
        cloud = o3d.geometry.PointCloud()
        cloud.points = o3d.utility.Vector3dVector(
            np.array([[0, 0, -2], [0, 0, 3], [0, 0, 1]], dtype=float)
        )
        up = parse_up_axis("+z")
        scene_min, scene_max = compute_scene_up_axis_range(cloud, up)
        self.assertAlmostEqual(scene_min, -2.0)
        self.assertAlmostEqual(scene_max, 3.0)

    def test_wrong_type_raises(self):
        with self.assertRaises(PlaneClassificationError):
            compute_scene_up_axis_range("not a cloud", parse_up_axis("+z"))

    def test_empty_cloud_raises(self):
        with self.assertRaises(PlaneClassificationError):
            compute_scene_up_axis_range(o3d.geometry.PointCloud(), parse_up_axis("+z"))


class TestGeometryDescriptionWithoutUpAxis(unittest.TestCase):
    def test_describes_flat_square_geometry(self):
        points = [(0, 0, 5), (1, 0, 5), (0, 1, 5), (1, 1, 5)]
        plane = _make_plane(points, normal=(0, 0, 1), d=-5.0)
        description = describe_plane(plane)

        self.assertEqual(description.centroid, (0.5, 0.5, 5.0))
        self.assertEqual(description.extent, (1.0, 1.0, 0.0))
        self.assertEqual(description.bounding_box_min, (0.0, 0.0, 5.0))
        self.assertEqual(description.bounding_box_max, (1.0, 1.0, 5.0))
        self.assertAlmostEqual(description.rms_residual, 0.0, places=9)
        self.assertEqual(description.classification, "unclassified (no orientation reference supplied)")
        self.assertIsNone(description.up_axis_label)

    def test_rms_and_max_residual_are_computed_correctly(self):
        points = [(0, 0, 5.0), (0, 0, 5.1), (0, 0, 4.9), (0, 0, 5.0)]
        plane = _make_plane(points, normal=(0, 0, 1), d=-5.0)
        description = describe_plane(plane)

        self.assertAlmostEqual(description.rms_residual, (0.02 / 4) ** 0.5, places=9)
        self.assertAlmostEqual(description.max_abs_residual, 0.1, places=9)

    def test_wrong_type_raises(self):
        with self.assertRaises(PlaneClassificationError):
            describe_plane("not a plane")

    def test_empty_inlier_cloud_raises(self):
        empty_plane = _make_plane([], normal=(0, 0, 1), d=0.0)
        with self.assertRaises(PlaneClassificationError):
            describe_plane(empty_plane)


class TestClassificationRequiresUpAxis(unittest.TestCase):
    def test_horizontal_plane_without_scene_range_stays_unclassified(self):
        points = [(x, y, 0.1) for x in range(5) for y in range(5)]
        plane = _make_plane(points, normal=(0, 0, 1), d=-0.1)
        description = describe_plane(plane, up_axis=parse_up_axis("+z"))
        self.assertIn("unclassified", description.classification)
        self.assertIn("no scene_up_axis_range", description.classification)

    def test_vertical_plane_without_scene_range_stays_unclassified(self):
        points = [(0.0, y, z) for y in range(10) for z in range(10)]
        plane = _make_plane(points, normal=(1, 0, 0), d=0.0)
        description = describe_plane(plane, up_axis=parse_up_axis("+z"))
        self.assertIn("unclassified", description.classification)
        self.assertIn("no scene_up_axis_range", description.classification)


class TestFloorCeilingClassification(unittest.TestCase):
    SCENE_RANGE = (0.0, 10.0)

    def test_horizontal_plane_near_low_extreme_is_floor_candidate(self):
        points = [(x, y, 0.1) for x in range(10) for y in range(10)]
        plane = _make_plane(points, normal=(0, 0, 1), d=-0.1)
        description = describe_plane(
            plane, up_axis=parse_up_axis("+z"), scene_up_axis_range=self.SCENE_RANGE
        )
        self.assertEqual(description.classification, "floor_candidate")

    def test_horizontal_plane_near_high_extreme_is_ceiling_candidate(self):
        points = [(x, y, 9.9) for x in range(10) for y in range(10)]
        plane = _make_plane(points, normal=(0, 0, 1), d=-9.9)
        description = describe_plane(
            plane, up_axis=parse_up_axis("+z"), scene_up_axis_range=self.SCENE_RANGE
        )
        self.assertEqual(description.classification, "ceiling_candidate")

    def test_horizontal_plane_in_the_middle_is_ambiguous(self):
        points = [(x, y, 5.0) for x in range(10) for y in range(10)]
        plane = _make_plane(points, normal=(0, 0, 1), d=-5.0)
        description = describe_plane(
            plane, up_axis=parse_up_axis("+z"), scene_up_axis_range=self.SCENE_RANGE
        )
        self.assertIn("unclassified", description.classification)
        self.assertIn("ambiguous vertical position", description.classification)

    def test_sign_flipped_normal_classifies_identically(self):
        points = [(x, y, 0.1) for x in range(10) for y in range(10)]
        plane_pos = _make_plane(points, normal=(0, 0, 1), d=-0.1, plane_index=0)
        plane_neg = _make_plane(points, normal=(0, 0, -1), d=0.1, plane_index=1)
        desc_pos = describe_plane(
            plane_pos, up_axis=parse_up_axis("+z"), scene_up_axis_range=self.SCENE_RANGE
        )
        desc_neg = describe_plane(
            plane_neg, up_axis=parse_up_axis("+z"), scene_up_axis_range=self.SCENE_RANGE
        )
        self.assertEqual(desc_pos.classification, "floor_candidate")
        self.assertEqual(desc_neg.classification, "floor_candidate")


class TestWallClassification(unittest.TestCase):
    SCENE_RANGE = (0.0, 10.0)

    def test_vertical_plane_with_large_extent_is_wall_candidate(self):
        points = [(0.0, y, z) for y in range(10) for z in np.linspace(0, 8, 10)]
        plane = _make_plane(points, normal=(1, 0, 0), d=0.0)
        description = describe_plane(
            plane, up_axis=parse_up_axis("+z"), scene_up_axis_range=self.SCENE_RANGE
        )
        self.assertEqual(description.classification, "wall_candidate")

    def test_vertical_plane_with_small_extent_stays_unclassified(self):
        points = [(0.0, y, z) for y in range(10) for z in np.linspace(0, 1, 10)]
        plane = _make_plane(points, normal=(1, 0, 0), d=0.0)
        description = describe_plane(
            plane, up_axis=parse_up_axis("+z"), scene_up_axis_range=self.SCENE_RANGE
        )
        self.assertIn("unclassified", description.classification)
        self.assertIn("insufficient", description.classification)


class TestObliqueOrientation(unittest.TestCase):
    def test_45_degree_plane_stays_unclassified(self):
        normal = (1 / np.sqrt(2), 0, 1 / np.sqrt(2))
        points = [(x, y, -x) for x in range(5) for y in range(5)]
        plane = _make_plane(points, normal=normal, d=0.0)
        description = describe_plane(
            plane, up_axis=parse_up_axis("+z"), scene_up_axis_range=(0.0, 10.0)
        )
        self.assertIn("unclassified", description.classification)
        self.assertIn("oblique", description.classification)


class TestValidation(unittest.TestCase):
    def setUp(self):
        points = [(x, y, 0.1) for x in range(5) for y in range(5)]
        self.plane = _make_plane(points, normal=(0, 0, 1), d=-0.1)

    def test_scene_range_with_min_greater_than_max_raises(self):
        with self.assertRaises(PlaneClassificationError):
            describe_plane(
                self.plane, up_axis=parse_up_axis("+z"), scene_up_axis_range=(5.0, 1.0)
            )

    def test_scene_range_with_nan_raises(self):
        with self.assertRaises(PlaneClassificationError):
            describe_plane(
                self.plane,
                up_axis=parse_up_axis("+z"),
                scene_up_axis_range=(float("nan"), 1.0),
            )

    def test_zero_horizontal_angle_tolerance_raises(self):
        with self.assertRaises(PlaneClassificationError):
            describe_plane(
                self.plane,
                up_axis=parse_up_axis("+z"),
                scene_up_axis_range=(0.0, 10.0),
                horizontal_angle_tolerance_deg=0.0,
            )

    def test_excessive_position_near_extreme_fraction_raises(self):
        with self.assertRaises(PlaneClassificationError):
            describe_plane(
                self.plane,
                up_axis=parse_up_axis("+z"),
                scene_up_axis_range=(0.0, 10.0),
                position_near_extreme_fraction=0.6,
            )

    def test_excessive_min_wall_vertical_extent_fraction_raises(self):
        with self.assertRaises(PlaneClassificationError):
            describe_plane(
                self.plane,
                up_axis=parse_up_axis("+z"),
                scene_up_axis_range=(0.0, 10.0),
                min_wall_vertical_extent_fraction=1.5,
            )


class TestDescribeDetectedPlanes(unittest.TestCase):
    def test_describes_every_plane_in_order(self):
        floor_points = [(x, y, 0.1) for x in range(10) for y in range(10)]
        wall_points = [(0.0, y, z) for y in range(10) for z in np.linspace(0, 8, 10)]
        planes = [
            _make_plane(floor_points, normal=(0, 0, 1), d=-0.1, plane_index=0),
            _make_plane(wall_points, normal=(1, 0, 0), d=0.0, plane_index=1),
        ]
        descriptions = describe_detected_planes(
            planes, up_axis=parse_up_axis("+z"), scene_up_axis_range=(0.0, 10.0)
        )
        self.assertEqual(len(descriptions), 2)
        self.assertEqual(descriptions[0].plane_index, 0)
        self.assertEqual(descriptions[0].classification, "floor_candidate")
        self.assertEqual(descriptions[1].plane_index, 1)
        self.assertEqual(descriptions[1].classification, "wall_candidate")


if __name__ == "__main__":
    unittest.main()
