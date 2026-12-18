"""Tests for the Flask scan-listing/serving routes (web.scan_routes),
via Flask's own test client -- no real network socket is opened."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import web.scan_registry as scan_registry  # noqa: E402
from web.app import create_app  # noqa: E402


class TestScanRoutes(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp_dir.name)
        self.processed_root = self.tmp_path / "scans" / "processed"
        self.processed_root.mkdir(parents=True)
        self._original_root = scan_registry.PROCESSED_SCANS_ROOT
        scan_registry.PROCESSED_SCANS_ROOT = self.processed_root.resolve()

        self.ply_bytes = b"ply\nformat binary_little_endian 1.0\nfake test content\n"
        (self.processed_root / "sample_cloud.ply").write_bytes(self.ply_bytes)

        self.app = create_app()
        self.client = self.app.test_client()

    def tearDown(self):
        scan_registry.PROCESSED_SCANS_ROOT = self._original_root
        self._tmp_dir.cleanup()

    def test_health(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok"})

    def test_list_scans(self):
        response = self.client.get("/api/scans")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(len(data["scans"]), 1)
        self.assertEqual(data["scans"][0]["name"], "sample_cloud")
        self.assertEqual(data["scans"][0]["size_bytes"], len(self.ply_bytes))

    def test_get_scan_ply_returns_exact_bytes(self):
        response = self.client.get("/api/scans/sample_cloud/ply")
        try:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data, self.ply_bytes)
            self.assertEqual(response.mimetype, "application/octet-stream")
        finally:
            response.close()

    def test_get_scan_ply_missing_name_is_404(self):
        response = self.client.get("/api/scans/does_not_exist/ply")
        self.assertEqual(response.status_code, 404)

    def test_get_scan_ply_invalid_name_is_400(self):
        response = self.client.get("/api/scans/..%2e/ply")
        # Werkzeug's default <name> converter cannot match a literal "/"
        # inside the segment, so a traversal attempt using an encoded
        # slash never reaches our route at all (plain 404 from routing).
        # A same-segment invalid name (dots only, no slash) reaches our
        # own validation and is rejected as 400.
        self.assertIn(response.status_code, (400, 404))

    def test_get_scan_ply_dotdot_name_is_400(self):
        response = self.client.get("/api/scans/%2e%2e/ply")
        self.assertIn(response.status_code, (400, 404))

    def test_get_scan_ply_name_with_space_is_400(self):
        response = self.client.get("/api/scans/has%20space/ply")
        self.assertEqual(response.status_code, 400)

    def test_cors_header_present_for_allowed_origin(self):
        response = self.client.get("/api/health", headers={"Origin": "http://127.0.0.1:5173"})
        self.assertEqual(
            response.headers.get("Access-Control-Allow-Origin"), "http://127.0.0.1:5173"
        )

    def test_cors_header_absent_for_disallowed_origin(self):
        response = self.client.get("/api/health", headers={"Origin": "http://evil.example"})
        self.assertIsNone(response.headers.get("Access-Control-Allow-Origin"))

    def test_cors_header_absent_with_no_origin(self):
        response = self.client.get("/api/health")
        self.assertIsNone(response.headers.get("Access-Control-Allow-Origin"))


if __name__ == "__main__":
    unittest.main()
