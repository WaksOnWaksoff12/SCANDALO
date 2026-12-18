"""Tests for the Flask measurement route (web.measurement_routes) --
confirms the HTTP layer is thin wiring around the existing Virgin 4
measurement engine, never a reimplementation of it."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import open3d as o3d  # noqa: E402

import web.scan_registry as scan_registry  # noqa: E402
from web.app import create_app  # noqa: E402

_REAL_PROCESSED_ROOT = scan_registry.PROCESSED_SCANS_ROOT
_REAL_BARRACKS_CLOUD = _REAL_PROCESSED_ROOT / "barracks_cloud.ply"


def _make_synthetic_cloud(num_points: int = 10) -> "o3d.geometry.PointCloud":
    # A simple, deterministic set of points along the X axis: point i at
    # (i, 0, 0). Distance between index i and j is then exactly |i - j|,
    # making every assertion below an exact-value check.
    points = np.zeros((num_points, 3))
    points[:, 0] = np.arange(num_points, dtype=float)
    cloud = o3d.geometry.PointCloud()
    cloud.points = o3d.utility.Vector3dVector(points)
    return cloud


class TestMeasurementRoute(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp_dir.name)
        self.processed_root = self.tmp_path / "scans" / "processed"
        self.processed_root.mkdir(parents=True)
        self._original_root = scan_registry.PROCESSED_SCANS_ROOT
        scan_registry.PROCESSED_SCANS_ROOT = self.processed_root.resolve()

        self.cloud = _make_synthetic_cloud()
        o3d.io.write_point_cloud(str(self.processed_root / "sample_cloud.ply"), self.cloud)

        self.app = create_app()
        self.client = self.app.test_client()

    def tearDown(self):
        scan_registry.PROCESSED_SCANS_ROOT = self._original_root
        self._tmp_dir.cleanup()

    def _measure(self, index_a, index_b, scan_name="sample_cloud"):
        return self.client.post(
            f"/api/scans/{scan_name}/measure",
            json={"point_a_index": index_a, "point_b_index": index_b},
        )

    def test_measures_exact_distance(self):
        response = self._measure(0, 5)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["measurement"]["distance"], 5.0)
        self.assertEqual(data["measurement"]["delta"], [5.0, 0.0, 0.0])

    def test_endpoints_carry_observed_point_provenance(self):
        response = self._measure(0, 5)
        data = response.get_json()
        self.assertEqual(data["endpoints"]["point_a"]["provenance"], "observed_point")
        self.assertEqual(data["endpoints"]["point_b"]["provenance"], "observed_point")
        self.assertEqual(data["endpoints"]["point_a"]["source_index"], 0)
        self.assertEqual(data["endpoints"]["point_b"]["source_index"], 5)

    def test_response_metadata_uses_scan_name_not_filesystem_path(self):
        response = self._measure(0, 5)
        data = response.get_json()
        self.assertEqual(data["metadata"]["source_path"], "sample_cloud")
        self.assertEqual(data["metadata"]["coordinate_units"], "unverified")

    def test_zero_length_measurement_is_not_an_error(self):
        response = self._measure(3, 3)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["measurement"]["distance"], 0.0)

    def test_standing_quality_notes_are_present(self):
        response = self._measure(0, 5)
        data = response.get_json()
        self.assertEqual(len(data["notes"]), 4)
        joined_notes = " ".join(data["notes"])
        self.assertIn("unverified", joined_notes.lower())
        self.assertIn("not been validated", joined_notes.lower())

    def test_missing_scan_is_404(self):
        response = self._measure(0, 5, scan_name="does_not_exist")
        self.assertEqual(response.status_code, 404)

    def test_missing_point_a_index_is_400(self):
        response = self.client.post(
            "/api/scans/sample_cloud/measure", json={"point_b_index": 5}
        )
        self.assertEqual(response.status_code, 400)

    def test_non_integer_index_is_400(self):
        response = self.client.post(
            "/api/scans/sample_cloud/measure",
            json={"point_a_index": "0", "point_b_index": 5},
        )
        self.assertEqual(response.status_code, 400)

    def test_boolean_index_is_400(self):
        # isinstance(True, int) is True in Python -- explicitly guarded
        # against in _parse_point_index.
        response = self.client.post(
            "/api/scans/sample_cloud/measure",
            json={"point_a_index": True, "point_b_index": 5},
        )
        self.assertEqual(response.status_code, 400)

    def test_out_of_range_index_is_400(self):
        response = self._measure(0, 999)
        self.assertEqual(response.status_code, 400)

    def test_non_json_body_is_400(self):
        response = self.client.post(
            "/api/scans/sample_cloud/measure", data=b"not json", content_type="text/plain"
        )
        self.assertEqual(response.status_code, 400)


@unittest.skipUnless(
    _REAL_BARRACKS_CLOUD.exists(),
    "Real processed scan 'scans/processed/barracks_cloud.ply' not present locally.",
)
class TestMeasurementRouteRealScan(unittest.TestCase):
    """Cross-checks the API's real-scan output against an independent
    Open3D read of the SAME file, done directly in this test -- not
    against a historical constant. (docs/virgin4_handoff.md section 6
    documents 1.543833366166063 for this same index pair, from a
    barracks_cloud.ply generated in an earlier session; re-running
    cli_preprocess.py's uniform mesh sampler, which is not seeded, can
    legitimately resample/reorder points differently on a later run of
    the SAME command against the SAME source OBJ -- Virgin 3's handoff
    already documents the analogous RANSAC stochasticity. A fixed
    historical distance is therefore not a safe assertion here; comparing
    against a fresh, independent read of the CURRENT file is.)"""

    def setUp(self):
        self.app = create_app()
        self.client = self.app.test_client()

    def test_matches_independent_open3d_read_of_same_file(self):
        points = np.asarray(o3d.io.read_point_cloud(str(_REAL_BARRACKS_CLOUD)).points)
        expected_distance = float(np.linalg.norm(points[0] - points[1000]))

        response = self.client.post(
            "/api/scans/barracks_cloud/measure",
            json={"point_a_index": 0, "point_b_index": 1000},
        )
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertAlmostEqual(data["measurement"]["distance"], expected_distance, places=9)


if __name__ == "__main__":
    unittest.main()
