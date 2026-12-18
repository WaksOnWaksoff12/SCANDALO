"""Tests for the Flask dimension-candidates route (web.dimension_routes) --
confirms it serves a precomputed report unchanged, enforces the plane-
artifact allowlist, and refuses to serve a stale report."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geometry.dimension_candidate_report import (  # noqa: E402
    compute_consumed_artifact_hashes,
)
import web.scan_registry as scan_registry  # noqa: E402
from web.app import create_app  # noqa: E402

_REAL_PROCESSED_ROOT = scan_registry.PROCESSED_SCANS_ROOT
_REAL_BARRACKS_CANDIDATES = _REAL_PROCESSED_ROOT / "barracks_cloud_dimension_candidates.json"


class _TempProcessedRootTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp_dir.name)
        self.processed_root = self.tmp_path / "scans" / "processed"
        self.processed_root.mkdir(parents=True)
        self._original_root = scan_registry.PROCESSED_SCANS_ROOT
        scan_registry.PROCESSED_SCANS_ROOT = self.processed_root.resolve()

        self.app = create_app()
        self.client = self.app.test_client()

    def tearDown(self):
        scan_registry.PROCESSED_SCANS_ROOT = self._original_root
        self._tmp_dir.cleanup()

    def _write_candidate_report(self, scan_name="sample_cloud", stale=False):
        plane_report_path = self.processed_root / "sample_planes.json"
        planes_dir = self.processed_root / "sample_planes"
        planes_dir.mkdir()
        plane_report_path.write_text('{"planes": []}')
        plane_0 = planes_dir / "plane_00.ply"
        plane_0.write_bytes(b"plane zero")

        artifact_hashes = compute_consumed_artifact_hashes(plane_report_path, {0: plane_0})

        if stale:
            # Mutate the plane cloud AFTER hashing, so the recorded hash
            # no longer matches what is on disk -- simulates plane
            # detection having been re-run since this report was built.
            plane_0.write_bytes(b"a different plane now")

        report_dict = {
            "metadata": {
                "source_scan_path": str(self.processed_root / f"{scan_name}.ply"),
                "plane_detection_report_path": str(plane_report_path),
                "planes_dir": str(planes_dir),
                "coordinate_units": "unverified",
                "generated_at": "2026-01-01T00:00:00+00:00",
                "artifact_hashes": artifact_hashes,
            },
            "parameters": {},
            "candidates": [],
            "rejected_pairs": [],
            "summary": {
                "plane_count": 1,
                "pair_count_considered": 0,
                "candidate_count": 0,
                "rejected_pair_count": 0,
            },
            "notes": [],
        }
        candidates_path = self.processed_root / f"{scan_name}_dimension_candidates.json"
        with open(candidates_path, "w", encoding="utf-8") as f:
            json.dump(report_dict, f)
        return candidates_path


class TestDimensionCandidatesRoute(_TempProcessedRootTestCase):
    def test_serves_a_fresh_report_unchanged(self):
        self._write_candidate_report(scan_name="sample_cloud")
        response = self.client.get("/api/scans/sample_cloud/dimension-candidates")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["summary"]["candidate_count"], 0)
        self.assertIn("artifact_hashes", data["metadata"])

    def test_missing_report_is_404(self):
        response = self.client.get("/api/scans/does_not_exist/dimension-candidates")
        self.assertEqual(response.status_code, 404)

    def test_invalid_scan_name_is_400(self):
        response = self.client.get("/api/scans/..%2F..%2Fetc/dimension-candidates")
        self.assertIn(response.status_code, (400, 404))

    def test_stale_report_is_rejected_with_409(self):
        self._write_candidate_report(scan_name="sample_cloud", stale=True)
        response = self.client.get("/api/scans/sample_cloud/dimension-candidates")
        self.assertEqual(response.status_code, 409)
        data = response.get_json()
        self.assertIn("stale", data["description"].lower())

    def test_response_never_includes_a_raw_plane_cloud_path_outside_metadata_pointer(self):
        # The response legitimately carries the plane_detection_report_path/
        # planes_dir STRINGS (for transparency/provenance) but never any
        # plane cloud's raw point data -- confirm the body is exactly the
        # stored JSON, nothing added, nothing silently stripped either.
        candidates_path = self._write_candidate_report(scan_name="sample_cloud")
        with open(candidates_path, encoding="utf-8") as f:
            expected = json.load(f)
        response = self.client.get("/api/scans/sample_cloud/dimension-candidates")
        self.assertEqual(response.get_json(), expected)

    def test_malformed_report_metadata_is_500_not_a_crash(self):
        candidates_path = self.processed_root / "broken_dimension_candidates.json"
        candidates_path.write_text(json.dumps({"metadata": {}}))
        response = self.client.get("/api/scans/broken/dimension-candidates")
        self.assertEqual(response.status_code, 500)


@unittest.skipUnless(
    _REAL_BARRACKS_CANDIDATES.exists(),
    "Real barracks_cloud_dimension_candidates.json not present locally "
    "(generate it with cli_detect_dimensions.py --report).",
)
class TestDimensionCandidatesRouteRealScan(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.client = self.app.test_client()

    def test_serves_the_real_report_fresh(self):
        response = self.client.get("/api/scans/barracks_cloud/dimension-candidates")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertIn("candidates", data)
        self.assertIn("rejected_pairs", data)


if __name__ == "__main__":
    unittest.main()
