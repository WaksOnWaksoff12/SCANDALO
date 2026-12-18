"""Tests for geometry.dimension_candidates (Virgin 6, Stage 6A)."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import open3d as o3d  # noqa: E402

from geometry.dimension_candidates import (  # noqa: E402
    DimensionCandidate,
    DimensionCandidateError,
    RejectedPlanePair,
    find_dimension_candidates,
)
from measurements.plane_snapping import PlaneCorrespondence  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_REAL_BARRACKS_CLOUD = _REPO_ROOT / "scans" / "processed" / "barracks_cloud.ply"
_REAL_PLANES_REPORT = _REPO_ROOT / "scans" / "processed" / "barracks_planes.json"
_REAL_PLANES_DIR = _REPO_ROOT / "scans" / "processed" / "barracks_planes"


def _grid_points(center, u_axis, v_axis, u_range, v_range, num=5, skip_center=False):
    center = np.array(center, dtype=float)
    u_axis = np.array(u_axis, dtype=float)
    v_axis = np.array(v_axis, dtype=float)
    us = np.linspace(-u_range, u_range, num)
    vs = np.linspace(-v_range, v_range, num)
    points = []
    for uu in us:
        for vv in vs:
            if skip_center and abs(uu) < 1e-9 and abs(vv) < 1e-9:
                continue
            points.append(center + uu * u_axis + vv * v_axis)
    return np.array(points)


def _make_cloud(points: np.ndarray) -> "o3d.geometry.PointCloud":
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(points)
    return cloud


def _make_correspondence(
    plane_index,
    points: np.ndarray,
    normal,
    support_fraction=0.5,
    rms_residual=0.001,
    max_abs_residual=0.003,
    classification="unclassified (no orientation reference supplied)",
):
    centroid = points.mean(axis=0)
    bbox_extent = points.max(axis=0) - points.min(axis=0)
    footprint_diagonal = float(np.linalg.norm(bbox_extent))
    return PlaneCorrespondence(
        plane_index=plane_index,
        derived_centroid=(float(centroid[0]), float(centroid[1]), float(centroid[2])),
        derived_normal=tuple(float(v) for v in normal),
        angle_to_reported_normal_deg=0.0,
        plane_cloud_point_count=len(points),
        plane_footprint_diagonal=footprint_diagonal,
        reported_rms_residual=rms_residual,
        reported_max_abs_residual=max_abs_residual,
        reported_inlier_fraction_of_original=support_fraction,
        reported_classification=classification,
    )


class TestAcceptedCandidate(unittest.TestCase):
    """A clean, fully-overlapping, well-separated parallel pair."""

    def setUp(self):
        self.points_a = _grid_points((0, 0, 0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        self.points_b = _grid_points((0, 0, 1.0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        self.corr_a = _make_correspondence(0, self.points_a, (0, 0, 1))
        self.corr_b = _make_correspondence(1, self.points_b, (0, 0, 1))
        self.clouds = {0: _make_cloud(self.points_a), 1: _make_cloud(self.points_b)}

    def test_pair_is_accepted(self):
        result = find_dimension_candidates(
            [self.corr_a, self.corr_b], self.clouds, distance_threshold=0.02
        )
        self.assertEqual(len(result.candidates), 1)
        self.assertEqual(result.rejected_pairs, [])
        self.assertEqual(result.pair_count_considered, 1)

    def test_separation_is_exact(self):
        result = find_dimension_candidates(
            [self.corr_a, self.corr_b], self.clouds, distance_threshold=0.02
        )
        candidate = result.candidates[0]
        self.assertAlmostEqual(candidate.separation, 1.0, places=9)
        self.assertAlmostEqual(candidate.parallel_angle_deg, 0.0, places=6)

    def test_overlap_fraction_is_full(self):
        result = find_dimension_candidates(
            [self.corr_a, self.corr_b], self.clouds, distance_threshold=0.02
        )
        self.assertAlmostEqual(result.candidates[0].overlap_fraction, 1.0, places=9)

    def test_endpoints_are_geometrically_consistent_with_separation(self):
        result = find_dimension_candidates(
            [self.corr_a, self.corr_b], self.clouds, distance_threshold=0.02
        )
        candidate = result.candidates[0]
        a = np.array(candidate.endpoint_a.coordinate)
        b = np.array(candidate.endpoint_b.coordinate)
        endpoint_distance = float(np.linalg.norm(b - a))
        self.assertAlmostEqual(endpoint_distance, candidate.separation, places=9)

    def test_endpoints_are_algorithmically_constructed_never_observed(self):
        result = find_dimension_candidates(
            [self.corr_a, self.corr_b], self.clouds, distance_threshold=0.02
        )
        candidate = result.candidates[0]
        self.assertEqual(candidate.endpoint_a.provenance, "algorithmically_constructed")
        self.assertEqual(candidate.endpoint_b.provenance, "algorithmically_constructed")

    def test_no_warnings_when_endpoints_have_dense_nearby_support(self):
        result = find_dimension_candidates(
            [self.corr_a, self.corr_b], self.clouds, distance_threshold=0.02
        )
        self.assertEqual(result.candidates[0].warnings, ())

    def test_does_not_mutate_input_clouds(self):
        before_a = np.array(self.clouds[0].points)
        before_b = np.array(self.clouds[1].points)
        find_dimension_candidates([self.corr_a, self.corr_b], self.clouds, distance_threshold=0.02)
        np.testing.assert_array_equal(np.array(self.clouds[0].points), before_a)
        np.testing.assert_array_equal(np.array(self.clouds[1].points), before_b)

    def test_rotated_and_translated_pair_gives_same_separation_and_overlap(self):
        """Numerical invariance: an arbitrary rigid transform applied to
        both planes together must not change the computed separation,
        overlap fraction, or parallel angle (up to floating tolerance)."""
        rotation = o3d.geometry.get_rotation_matrix_from_axis_angle(
            np.array([0.3, 0.7, 0.1])
        )
        translation = np.array([5.0, -3.0, 2.0])

        rotated_a = (rotation @ self.points_a.T).T + translation
        rotated_b = (rotation @ self.points_b.T).T + translation
        normal_rotated = rotation @ np.array([0.0, 0.0, 1.0])

        corr_a = _make_correspondence(0, rotated_a, normal_rotated)
        corr_b = _make_correspondence(1, rotated_b, normal_rotated)
        clouds = {0: _make_cloud(rotated_a), 1: _make_cloud(rotated_b)}

        result = find_dimension_candidates([corr_a, corr_b], clouds, distance_threshold=0.02)
        self.assertEqual(len(result.candidates), 1)
        candidate = result.candidates[0]
        self.assertAlmostEqual(candidate.separation, 1.0, places=6)
        self.assertAlmostEqual(candidate.overlap_fraction, 1.0, places=6)
        self.assertAlmostEqual(candidate.parallel_angle_deg, 0.0, places=5)


class TestRejectionCases(unittest.TestCase):
    def test_nonparallel_pair_is_rejected(self):
        points_a = _grid_points((0, 0, 0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        points_b = _grid_points((0, 0, 0), (0, 1, 0), (0, 0, 1), 2.0, 2.0)
        corr_a = _make_correspondence(0, points_a, (0, 0, 1))
        corr_b = _make_correspondence(1, points_b, (1, 0, 0))
        clouds = {0: _make_cloud(points_a), 1: _make_cloud(points_b)}

        result = find_dimension_candidates([corr_a, corr_b], clouds, distance_threshold=0.02)
        self.assertEqual(result.candidates, [])
        self.assertEqual(len(result.rejected_pairs), 1)
        self.assertTrue(any("not parallel enough" in r for r in result.rejected_pairs[0].reasons))

    def test_disconnected_pair_is_rejected_for_insufficient_overlap(self):
        points_a = _grid_points((0, 0, 0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        points_b = _grid_points((100, 100, 1.0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        corr_a = _make_correspondence(0, points_a, (0, 0, 1))
        corr_b = _make_correspondence(1, points_b, (0, 0, 1))
        clouds = {0: _make_cloud(points_a), 1: _make_cloud(points_b)}

        result = find_dimension_candidates([corr_a, corr_b], clouds, distance_threshold=0.02)
        self.assertEqual(result.candidates, [])
        self.assertEqual(len(result.rejected_pairs), 1)
        self.assertTrue(
            any("insufficient overlap" in r for r in result.rejected_pairs[0].reasons)
        )

    def test_near_coincident_pair_is_rejected_as_degenerate(self):
        points_a = _grid_points((0, 0, 0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        points_b = _grid_points((0, 0, 0.001), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        corr_a = _make_correspondence(0, points_a, (0, 0, 1))
        corr_b = _make_correspondence(1, points_b, (0, 0, 1))
        clouds = {0: _make_cloud(points_a), 1: _make_cloud(points_b)}

        result = find_dimension_candidates([corr_a, corr_b], clouds, distance_threshold=0.02)
        self.assertEqual(result.candidates, [])
        self.assertEqual(len(result.rejected_pairs), 1)
        self.assertTrue(any("degenerate" in r for r in result.rejected_pairs[0].reasons))

    def test_low_support_pair_is_rejected(self):
        points_a = _grid_points((0, 0, 0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        points_b = _grid_points((0, 0, 1.0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        corr_a = _make_correspondence(0, points_a, (0, 0, 1), support_fraction=0.5)
        corr_b = _make_correspondence(1, points_b, (0, 0, 1), support_fraction=0.01)
        clouds = {0: _make_cloud(points_a), 1: _make_cloud(points_b)}

        result = find_dimension_candidates(
            [corr_a, corr_b], clouds, distance_threshold=0.02, min_support_fraction=0.03
        )
        self.assertEqual(result.candidates, [])
        self.assertEqual(len(result.rejected_pairs), 1)
        self.assertTrue(
            any("support fraction" in r for r in result.rejected_pairs[0].reasons)
        )

    def test_sparse_endpoint_support_rejects_outright_when_far_beyond_rejection_fraction(self):
        # Plane B has only two points, both far from the overlap-region
        # center -- the constructed endpoint on B has no nearby real
        # support at all.
        points_a = _grid_points((0, 0, 0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        points_b = np.array(
            [
                [-2.0, -2.0, 1.0],
                [2.0, 2.0, 1.0],
            ]
        )
        corr_a = _make_correspondence(0, points_a, (0, 0, 1))
        corr_b = _make_correspondence(1, points_b, (0, 0, 1))
        clouds = {0: _make_cloud(points_a), 1: _make_cloud(points_b)}

        result = find_dimension_candidates([corr_a, corr_b], clouds, distance_threshold=0.02)
        self.assertEqual(result.candidates, [])
        self.assertEqual(len(result.rejected_pairs), 1)
        self.assertTrue(
            any("lacks nearby observed support" in r for r in result.rejected_pairs[0].reasons)
        )

    def test_rejected_pair_evidence_includes_whatever_was_computed(self):
        points_a = _grid_points((0, 0, 0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        points_b = _grid_points((100, 100, 1.0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        corr_a = _make_correspondence(0, points_a, (0, 0, 1))
        corr_b = _make_correspondence(1, points_b, (0, 0, 1))
        clouds = {0: _make_cloud(points_a), 1: _make_cloud(points_b)}

        result = find_dimension_candidates([corr_a, corr_b], clouds, distance_threshold=0.02)
        evidence = result.rejected_pairs[0].evidence
        self.assertIn("separation", evidence)
        self.assertIn("overlap_fraction", evidence)


class TestEndpointSupportWarning(unittest.TestCase):
    def test_sparse_but_not_rejected_support_produces_a_warning_not_a_rejection(self):
        points_a = _grid_points((0, 0, 0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        # Same grid as A, but with the exact-center point removed so the
        # nearest real point to the overlap center is one grid step
        # (1.0) away -- a noticeable but not catastrophic gap relative
        # to this plane's ~5.66 footprint diagonal (~17.7%), between the
        # default warning (10%) and rejection (30%) fractions.
        points_b = _grid_points(
            (0, 0, 1.0), (1, 0, 0), (0, 1, 0), 2.0, 2.0, skip_center=True
        )
        corr_a = _make_correspondence(0, points_a, (0, 0, 1))
        corr_b = _make_correspondence(1, points_b, (0, 0, 1))
        clouds = {0: _make_cloud(points_a), 1: _make_cloud(points_b)}

        result = find_dimension_candidates([corr_a, corr_b], clouds, distance_threshold=0.02)
        self.assertEqual(len(result.candidates), 1)
        self.assertEqual(result.rejected_pairs, [])
        candidate = result.candidates[0]
        self.assertEqual(len(candidate.warnings), 1)
        self.assertIn("limited nearby observed support", candidate.warnings[0])


class TestNoisyAcceptedCase(unittest.TestCase):
    def test_small_residual_scatter_still_accepted_with_quality_context(self):
        rng = np.random.default_rng(42)
        points_a = _grid_points((0, 0, 0), (1, 0, 0), (0, 1, 0), 2.0, 2.0, num=9)
        points_b = _grid_points((0, 0, 1.0), (1, 0, 0), (0, 1, 0), 2.0, 2.0, num=9)
        points_a = points_a + rng.normal(scale=0.002, size=points_a.shape)
        points_b = points_b + rng.normal(scale=0.002, size=points_b.shape)

        corr_a = _make_correspondence(0, points_a, (0, 0, 1), rms_residual=0.002, max_abs_residual=0.006)
        corr_b = _make_correspondence(1, points_b, (0, 0, 1), rms_residual=0.002, max_abs_residual=0.006)
        clouds = {0: _make_cloud(points_a), 1: _make_cloud(points_b)}

        result = find_dimension_candidates([corr_a, corr_b], clouds, distance_threshold=0.02)
        self.assertEqual(len(result.candidates), 1)
        candidate = result.candidates[0]
        self.assertAlmostEqual(candidate.separation, 1.0, delta=0.01)
        self.assertEqual(candidate.rms_residual_a, 0.002)
        self.assertEqual(candidate.max_abs_residual_a, 0.006)


class TestFitResidualsNeverPresentedAsUncertaintyBound(unittest.TestCase):
    def test_candidate_carries_residuals_as_plain_fields_not_an_error_bound(self):
        points_a = _grid_points((0, 0, 0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        points_b = _grid_points((0, 0, 1.0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        corr_a = _make_correspondence(0, points_a, (0, 0, 1), rms_residual=0.005, max_abs_residual=0.02)
        corr_b = _make_correspondence(1, points_b, (0, 0, 1))
        clouds = {0: _make_cloud(points_a), 1: _make_cloud(points_b)}

        result = find_dimension_candidates([corr_a, corr_b], clouds, distance_threshold=0.02)
        candidate = result.candidates[0]
        # The dataclass only ever stores the raw residual numbers -- no
        # "uncertainty"/"error_bound"/"accuracy" field exists anywhere on
        # DimensionCandidate, by construction (see dataclasses.fields()).
        field_names = {f.name for f in candidate.__dataclass_fields__.values()}
        for forbidden in ("uncertainty", "error_bound", "accuracy", "confidence_interval"):
            self.assertNotIn(forbidden, field_names)
        self.assertEqual(candidate.rms_residual_a, 0.005)


class TestValidation(unittest.TestCase):
    def setUp(self):
        self.points_a = _grid_points((0, 0, 0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        self.points_b = _grid_points((0, 0, 1.0), (1, 0, 0), (0, 1, 0), 2.0, 2.0)
        self.corr_a = _make_correspondence(0, self.points_a, (0, 0, 1))
        self.corr_b = _make_correspondence(1, self.points_b, (0, 0, 1))
        self.clouds = {0: _make_cloud(self.points_a), 1: _make_cloud(self.points_b)}

    def test_rejects_non_correspondence_list(self):
        with self.assertRaises(DimensionCandidateError):
            find_dimension_candidates([{"not": "a correspondence"}], self.clouds, distance_threshold=0.02)

    def test_rejects_mismatched_cloud_keys(self):
        with self.assertRaises(DimensionCandidateError):
            find_dimension_candidates(
                [self.corr_a, self.corr_b], {0: self.clouds[0]}, distance_threshold=0.02
            )

    def test_rejects_duplicate_plane_index(self):
        duplicate = _make_correspondence(0, self.points_b, (0, 0, 1))
        with self.assertRaises(DimensionCandidateError):
            find_dimension_candidates(
                [self.corr_a, duplicate], {0: self.clouds[0]}, distance_threshold=0.02
            )

    def test_rejects_non_positive_distance_threshold(self):
        with self.assertRaises(DimensionCandidateError):
            find_dimension_candidates(
                [self.corr_a, self.corr_b], self.clouds, distance_threshold=0.0
            )

    def test_rejects_out_of_range_angle_tolerance(self):
        with self.assertRaises(DimensionCandidateError):
            find_dimension_candidates(
                [self.corr_a, self.corr_b],
                self.clouds,
                distance_threshold=0.02,
                angle_tolerance_deg=0.0,
            )

    def test_rejects_inconsistent_warning_and_rejection_fractions(self):
        with self.assertRaises(DimensionCandidateError):
            find_dimension_candidates(
                [self.corr_a, self.corr_b],
                self.clouds,
                distance_threshold=0.02,
                endpoint_support_warning_fraction=0.5,
                endpoint_support_rejection_fraction=0.3,
            )

    def test_fewer_than_two_planes_yields_no_candidates_and_is_not_an_error(self):
        result = find_dimension_candidates([self.corr_a], {0: self.clouds[0]}, distance_threshold=0.02)
        self.assertEqual(result.candidates, [])
        self.assertEqual(result.rejected_pairs, [])
        self.assertEqual(result.pair_count_considered, 0)
        self.assertEqual(result.plane_count, 1)


@unittest.skipUnless(
    _REAL_BARRACKS_CLOUD.exists() and _REAL_PLANES_REPORT.exists() and _REAL_PLANES_DIR.is_dir(),
    "Real barracks scan, plane-detection report, and saved plane clouds not present locally.",
)
class TestRealBarracksIntegration(unittest.TestCase):
    """Structural-only assertions against the real Virgin 3 plane output --
    there is no ground truth for "the correct number of dimension
    candidates" (same discipline as every prior milestone's real-scan test)."""

    def test_runs_without_exception_and_produces_well_formed_output(self):
        from measurements.plane_snapping import verify_plane_correspondence

        with open(_REAL_PLANES_REPORT, encoding="utf-8") as f:
            report = json.load(f)

        correspondences = []
        clouds = {}
        for entry in report["planes"]:
            plane_index = entry["plane_index"]
            plane_cloud_path = _REAL_PLANES_DIR / f"plane_{plane_index:02d}.ply"
            if not plane_cloud_path.exists():
                continue
            plane_cloud = o3d.io.read_point_cloud(str(plane_cloud_path))
            correspondence = verify_plane_correspondence(
                plane_cloud, report, plane_index, str(_REAL_BARRACKS_CLOUD)
            )
            correspondences.append(correspondence)
            clouds[plane_index] = plane_cloud

        distance_threshold = report["parameters"]["distance_threshold"]
        result = find_dimension_candidates(correspondences, clouds, distance_threshold=distance_threshold)

        self.assertGreaterEqual(len(result.candidates) + len(result.rejected_pairs), result.pair_count_considered)
        for candidate in result.candidates:
            self.assertIsInstance(candidate, DimensionCandidate)
            self.assertGreater(candidate.separation, 0.0)
            self.assertGreaterEqual(candidate.overlap_fraction, 0.0)
            self.assertLessEqual(candidate.overlap_fraction, 1.0)
        for rejected in result.rejected_pairs:
            self.assertIsInstance(rejected, RejectedPlanePair)
            self.assertGreater(len(rejected.reasons), 0)


if __name__ == "__main__":
    unittest.main()
