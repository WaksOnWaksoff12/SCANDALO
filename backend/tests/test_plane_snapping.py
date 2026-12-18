"""Tests for measurements.plane_snapping.

Synthetic planar point clouds + hand-built report dicts (matching the
exact schema plane_detection_report.py.to_dict() produces) for all
exact-value and rejection-path assertions. Report fixtures that are
expected to pass correspondence use the cloud's own actual centroid and
extent (computed once, the same way verify_plane_correspondence derives
them) rather than a guessed value, so the centroid/extent consistency
checks added after the safety review are exercised honestly rather than
bypassed. A separate opt-in suite at the bottom runs the real Virgin 3
detection pipeline end-to-end against the real processed point cloud
from Virgin 2 (scans/processed/barracks_cloud.ply), structural checks
only.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.multi_plane_detector import detect_planes  # noqa: E402
from geometry.plane_classifier import describe_detected_planes  # noqa: E402
from geometry.plane_detection_report import new_plane_detection_report  # noqa: E402
from measurements.measurement_point import (  # noqa: E402
    EndpointProvenance,
    point_from_coordinate,
)
from measurements.plane_snapping import (  # noqa: E402
    PlaneCorrespondence,
    PlaneSnapError,
    snap_to_plane,
    verify_plane_correspondence,
)
import measurements.plane_snapping as plane_snapping_module  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REAL_PROCESSED_CLOUD_PATH = PROJECT_ROOT / "scans" / "processed" / "barracks_cloud.ply"

SCAN_PATH = "scans/processed/synthetic_cloud.ply"


def _make_plane_cloud(num_points=300, seed=11, plane_z=5.0, noise_std=0.001, extent=2.0):
    rng = np.random.default_rng(seed)
    xy = rng.uniform(-extent, extent, size=(num_points, 2))
    z = np.full(num_points, plane_z) + rng.normal(0, noise_std, size=num_points)
    points = np.column_stack([xy, z])
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(points)
    return cloud


def _actual_centroid_and_extent(cloud):
    """The exact centroid/extent verify_plane_correspondence would itself
    derive from `cloud` -- used to build report fixtures that are
    expected to pass the centroid/extent consistency checks honestly."""
    points = np.asarray(cloud.points)
    centroid = tuple(float(v) for v in points.mean(axis=0))
    extent = tuple(float(v) for v in (points.max(axis=0) - points.min(axis=0)))
    return centroid, extent


def _make_report(plane_index, inlier_count, normal, centroid=None, extent=None,
                  rms_residual=0.001, max_abs_residual=0.003,
                  inlier_fraction=0.5, classification="unclassified (no orientation reference supplied)",
                  source_path=SCAN_PATH):
    if centroid is None:
        centroid = (0.0, 0.0, 5.0)
    if extent is None:
        extent = (4.0, 4.0, 0.0)
    return {
        "metadata": {"source_path": source_path, "coordinate_units": "unverified"},
        "parameters": {"distance_threshold": 0.02},
        "planes": [
            {
                "plane_index": plane_index,
                "normal": list(normal),
                "centroid": list(centroid),
                "extent": list(extent),
                "bounding_box_min": [-2.0, -2.0, 5.0],
                "bounding_box_max": [2.0, 2.0, 5.0],
                "inlier_count": inlier_count,
                "inlier_fraction_of_original": inlier_fraction,
                "rms_residual": rms_residual,
                "max_abs_residual": max_abs_residual,
                "classification": classification,
                "classification_evidence": {},
                "warnings": [],
            }
        ],
        "summary": {"plane_count": 1},
        "notes": [],
    }


class TestVerifyPlaneCorrespondence(unittest.TestCase):
    def setUp(self):
        self.cloud = _make_plane_cloud()
        self.centroid, self.extent = _actual_centroid_and_extent(self.cloud)
        self.report = _make_report(
            0, len(self.cloud.points), normal=(0.0, 0.0, 1.0),
            centroid=self.centroid, extent=self.extent,
        )

    def test_valid_correspondence_succeeds(self):
        correspondence = verify_plane_correspondence(self.cloud, self.report, 0, SCAN_PATH)
        self.assertIsInstance(correspondence, PlaneCorrespondence)
        self.assertEqual(correspondence.plane_index, 0)
        self.assertAlmostEqual(correspondence.derived_centroid[2], 5.0, places=2)
        # Derived normal should be close to (0,0,1) up to sign.
        self.assertAlmostEqual(abs(correspondence.derived_normal[2]), 1.0, places=2)
        self.assertLess(correspondence.angle_to_reported_normal_deg, 10.0)
        self.assertEqual(correspondence.reported_rms_residual, 0.001)
        self.assertEqual(correspondence.reported_classification, self.report["planes"][0]["classification"])
        self.assertGreater(correspondence.plane_footprint_diagonal, 0.0)

    def test_source_path_mismatch_rejects(self):
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, self.report, 0, "a/different/path.ply")

    def test_inlier_count_mismatch_rejects(self):
        mismatched_report = _make_report(
            0, len(self.cloud.points) + 50, normal=(0.0, 0.0, 1.0),
            centroid=self.centroid, extent=self.extent,
        )
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, mismatched_report, 0, SCAN_PATH)

    def test_normal_angle_mismatch_rejects(self):
        # Reported normal points sideways; real cloud is a horizontal plane.
        bad_report = _make_report(
            0, len(self.cloud.points), normal=(1.0, 0.0, 0.0),
            centroid=self.centroid, extent=self.extent,
        )
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, bad_report, 0, SCAN_PATH)

    def test_normal_opposite_sign_still_accepted(self):
        # Sign ambiguity must not cause a false rejection.
        signed_report = _make_report(
            0, len(self.cloud.points), normal=(0.0, 0.0, -1.0),
            centroid=self.centroid, extent=self.extent,
        )
        correspondence = verify_plane_correspondence(self.cloud, signed_report, 0, SCAN_PATH)
        self.assertLess(correspondence.angle_to_reported_normal_deg, 10.0)

    def test_centroid_mismatch_rejects(self):
        # Same count/normal/extent, but centroid far from the cloud's real one.
        far_centroid = (self.centroid[0] + 50.0, self.centroid[1], self.centroid[2])
        bad_report = _make_report(
            0, len(self.cloud.points), normal=(0.0, 0.0, 1.0),
            centroid=far_centroid, extent=self.extent,
        )
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, bad_report, 0, SCAN_PATH)

    def test_extent_mismatch_rejects(self):
        # Same count/normal/centroid, but a wildly different reported extent.
        bad_extent = (self.extent[0] * 100.0, self.extent[1] * 100.0, self.extent[2])
        bad_report = _make_report(
            0, len(self.cloud.points), normal=(0.0, 0.0, 1.0),
            centroid=self.centroid, extent=bad_extent,
        )
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, bad_report, 0, SCAN_PATH)

    def test_small_centroid_difference_within_tolerance_accepted(self):
        # A tiny difference (well within centroid_tolerance_fraction) must
        # not cause a false rejection -- e.g. float32 PLY round-trip noise.
        nudged_centroid = (self.centroid[0] + 1e-6, self.centroid[1], self.centroid[2])
        report = _make_report(
            0, len(self.cloud.points), normal=(0.0, 0.0, 1.0),
            centroid=nudged_centroid, extent=self.extent,
        )
        correspondence = verify_plane_correspondence(self.cloud, report, 0, SCAN_PATH)
        self.assertIsInstance(correspondence, PlaneCorrespondence)

    def test_missing_plane_index_rejects(self):
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, self.report, 5, SCAN_PATH)

    def test_missing_metadata_rejects(self):
        broken_report = _make_report(
            0, len(self.cloud.points), normal=(0.0, 0.0, 1.0),
            centroid=self.centroid, extent=self.extent,
        )
        del broken_report["metadata"]
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, broken_report, 0, SCAN_PATH)

    def test_missing_planes_list_rejects(self):
        broken_report = {"metadata": {"source_path": SCAN_PATH}}
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, broken_report, 0, SCAN_PATH)

    def test_malformed_plane_entry_rejects(self):
        broken_report = _make_report(
            0, len(self.cloud.points), normal=(0.0, 0.0, 1.0),
            centroid=self.centroid, extent=self.extent,
        )
        del broken_report["planes"][0]["rms_residual"]
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, broken_report, 0, SCAN_PATH)

    def test_missing_centroid_field_rejects(self):
        broken_report = _make_report(
            0, len(self.cloud.points), normal=(0.0, 0.0, 1.0),
            centroid=self.centroid, extent=self.extent,
        )
        del broken_report["planes"][0]["centroid"]
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, broken_report, 0, SCAN_PATH)

    def test_missing_extent_field_rejects(self):
        broken_report = _make_report(
            0, len(self.cloud.points), normal=(0.0, 0.0, 1.0),
            centroid=self.centroid, extent=self.extent,
        )
        del broken_report["planes"][0]["extent"]
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, broken_report, 0, SCAN_PATH)

    def test_degenerate_reported_normal_rejects(self):
        bad_report = _make_report(
            0, len(self.cloud.points), normal=(0.0, 0.0, 0.0),
            centroid=self.centroid, extent=self.extent,
        )
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, bad_report, 0, SCAN_PATH)

    def test_wrong_type_plane_cloud_rejects(self):
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence("not a cloud", self.report, 0, SCAN_PATH)

    def test_empty_plane_cloud_rejects(self):
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(o3d.geometry.PointCloud(), self.report, 0, SCAN_PATH)

    def test_invalid_angle_tolerance_rejects(self):
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, self.report, 0, SCAN_PATH, angle_tolerance_deg=0.0)
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(self.cloud, self.report, 0, SCAN_PATH, angle_tolerance_deg=90.0)

    def test_invalid_centroid_tolerance_rejects(self):
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(
                self.cloud, self.report, 0, SCAN_PATH, centroid_tolerance_fraction=0.0
            )
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(
                self.cloud, self.report, 0, SCAN_PATH, centroid_tolerance_fraction=2.0
            )

    def test_invalid_extent_tolerance_rejects(self):
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(
                self.cloud, self.report, 0, SCAN_PATH, extent_tolerance_fraction=0.0
            )
        with self.assertRaises(PlaneSnapError):
            verify_plane_correspondence(
                self.cloud, self.report, 0, SCAN_PATH, extent_tolerance_fraction=3.0
            )

    def test_does_not_mutate_plane_cloud(self):
        before = np.asarray(self.cloud.points).copy()
        verify_plane_correspondence(self.cloud, self.report, 0, SCAN_PATH)
        after = np.asarray(self.cloud.points)
        np.testing.assert_array_equal(before, after)


class TestCorrespondenceQualifyingLanguage(unittest.TestCase):
    """Per the safety review: the module must accurately qualify what its
    correspondence checks do and do not guarantee, not just silently rely
    on them."""

    def test_module_docstring_states_not_a_proof_of_identity(self):
        docstring = plane_snapping_module.__doc__ or ""
        self.assertIn("not a", docstring.lower())
        self.assertIn("heuristic", docstring.lower())


class TestSnapToPlane(unittest.TestCase):
    def setUp(self):
        self.cloud = _make_plane_cloud(noise_std=0.0)  # exactly flat for exact-value assertions
        self.centroid, self.extent = _actual_centroid_and_extent(self.cloud)
        self.report = _make_report(
            0, len(self.cloud.points), normal=(0.0, 0.0, 1.0),
            centroid=self.centroid, extent=self.extent,
        )
        self.correspondence = verify_plane_correspondence(self.cloud, self.report, 0, SCAN_PATH)

    def test_nearest_mode_returns_actual_point(self):
        raw = point_from_coordinate((0.5, 0.5, 100.0), "manual_pick")
        snapped = snap_to_plane(raw, self.cloud, self.correspondence, "nearest", "plane_0_snap")
        self.assertIs(snapped.provenance, EndpointProvenance.OBSERVED_POINT)
        points = np.asarray(self.cloud.points)
        np.testing.assert_allclose(snapped.coordinate, points[snapped.source_index])
        self.assertEqual(snapped.nearest_observed_distance, 0.0)
        self.assertEqual(snapped.details["snap_mode"], "nearest")
        self.assertEqual(snapped.details["plane_index"], 0)
        self.assertGreater(snapped.details["snap_displacement"], 0.0)

    def test_nearest_mode_zero_displacement_when_pick_is_exact(self):
        points = np.asarray(self.cloud.points)
        exact_coord = tuple(float(v) for v in points[7])
        raw = point_from_coordinate(exact_coord, "manual_pick")
        snapped = snap_to_plane(raw, self.cloud, self.correspondence, "nearest", "plane_0_snap")
        self.assertAlmostEqual(snapped.details["snap_displacement"], 0.0, places=9)

    def test_projected_mode_lands_on_plane(self):
        raw = point_from_coordinate((0.5, 0.5, 100.0), "manual_pick")
        snapped = snap_to_plane(raw, self.cloud, self.correspondence, "projected", "plane_0_snap")
        self.assertIs(snapped.provenance, EndpointProvenance.PROJECTED_POINT)
        # Flat plane at z=5.0 (noise_std=0.0): projected z should land at 5.0.
        self.assertAlmostEqual(snapped.coordinate[2], 5.0, places=6)
        self.assertAlmostEqual(snapped.coordinate[0], 0.5, places=6)
        self.assertAlmostEqual(snapped.coordinate[1], 0.5, places=6)
        self.assertAlmostEqual(snapped.details["snap_displacement"], 95.0, places=3)
        self.assertIsNotNone(snapped.nearest_observed_distance)
        self.assertGreaterEqual(snapped.nearest_observed_distance, 0.0)
        self.assertEqual(snapped.details["snap_mode"], "projected")

    def test_projected_mode_zero_displacement_when_already_on_plane(self):
        raw = point_from_coordinate((0.3, -0.3, 5.0), "manual_pick")
        snapped = snap_to_plane(raw, self.cloud, self.correspondence, "projected", "plane_0_snap")
        self.assertAlmostEqual(snapped.details["snap_displacement"], 0.0, places=6)
        self.assertAlmostEqual(snapped.coordinate[0], 0.3, places=6)
        self.assertAlmostEqual(snapped.coordinate[1], -0.3, places=6)

    def test_projected_point_never_labeled_observed(self):
        raw = point_from_coordinate((10.0, 10.0, 10.0), "manual_pick")
        snapped = snap_to_plane(raw, self.cloud, self.correspondence, "projected", "plane_0_snap")
        self.assertNotEqual(snapped.provenance, EndpointProvenance.OBSERVED_POINT)
        self.assertIsNone(snapped.source_index)

    def test_large_coordinate_pick(self):
        raw = point_from_coordinate((1e6, -1e6, 1e6), "manual_pick")
        nearest = snap_to_plane(raw, self.cloud, self.correspondence, "nearest", "label")
        projected = snap_to_plane(raw, self.cloud, self.correspondence, "projected", "label")
        self.assertTrue(np.all(np.isfinite(nearest.coordinate)))
        self.assertTrue(np.all(np.isfinite(projected.coordinate)))

    def test_invalid_mode_raises(self):
        raw = point_from_coordinate((0.0, 0.0, 0.0), "manual_pick")
        with self.assertRaises(PlaneSnapError):
            snap_to_plane(raw, self.cloud, self.correspondence, "teleport", "label")

    def test_wrong_type_point_raises(self):
        with self.assertRaises(PlaneSnapError):
            snap_to_plane((0.0, 0.0, 0.0), self.cloud, self.correspondence, "nearest", "label")

    def test_wrong_type_plane_cloud_raises(self):
        raw = point_from_coordinate((0.0, 0.0, 0.0), "manual_pick")
        with self.assertRaises(PlaneSnapError):
            snap_to_plane(raw, "not a cloud", self.correspondence, "nearest", "label")

    def test_empty_plane_cloud_raises(self):
        raw = point_from_coordinate((0.0, 0.0, 0.0), "manual_pick")
        with self.assertRaises(PlaneSnapError):
            snap_to_plane(raw, o3d.geometry.PointCloud(), self.correspondence, "nearest", "label")

    def test_does_not_mutate_plane_cloud_or_point(self):
        raw = point_from_coordinate((0.5, 0.5, 100.0), "manual_pick")
        cloud_before = np.asarray(self.cloud.points).copy()
        coord_before = raw.coordinate
        snap_to_plane(raw, self.cloud, self.correspondence, "nearest", "label")
        snap_to_plane(raw, self.cloud, self.correspondence, "projected", "label")
        np.testing.assert_array_equal(cloud_before, np.asarray(self.cloud.points))
        self.assertEqual(raw.coordinate, coord_before)


@unittest.skipUnless(
    REAL_PROCESSED_CLOUD_PATH.exists(),
    "Real processed point cloud not present locally; skipping real-data integration test.",
)
class TestRealDetectionPipeline(unittest.TestCase):
    """End-to-end against the actual Virgin 3 detection pipeline: no
    hand-built fixtures, the real detect_planes()/describe_detected_planes()/
    new_plane_detection_report() output is used directly."""

    def test_snap_against_a_real_detected_plane(self):
        real_cloud = o3d.io.read_point_cloud(str(REAL_PROCESSED_CLOUD_PATH))
        detection_result = detect_planes(
            real_cloud, distance_threshold=0.02, ransac_n=3, num_iterations=200, max_planes=2,
            min_inlier_count=500,
        )
        self.assertGreaterEqual(len(detection_result.planes), 1)
        descriptions = describe_detected_planes(detection_result.planes)
        report = new_plane_detection_report(
            str(REAL_PROCESSED_CLOUD_PATH), detection_result, descriptions
        ).to_dict()

        plane = detection_result.planes[0]
        correspondence = verify_plane_correspondence(
            plane.inlier_cloud, report, plane.plane_index, str(REAL_PROCESSED_CLOUD_PATH)
        )
        self.assertEqual(correspondence.plane_index, plane.plane_index)
        self.assertGreater(correspondence.plane_footprint_diagonal, 0.0)

        centroid = tuple(float(v) for v in np.asarray(plane.inlier_cloud.points).mean(axis=0))
        raw = point_from_coordinate(centroid, str(REAL_PROCESSED_CLOUD_PATH))
        nearest = snap_to_plane(raw, plane.inlier_cloud, correspondence, "nearest", "real_plane")
        projected = snap_to_plane(raw, plane.inlier_cloud, correspondence, "projected", "real_plane")
        self.assertTrue(np.all(np.isfinite(nearest.coordinate)))
        self.assertTrue(np.all(np.isfinite(projected.coordinate)))


if __name__ == "__main__":
    unittest.main()
