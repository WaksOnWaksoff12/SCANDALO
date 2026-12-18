"""Tests for web.plane_artifact_registry -- the allowlist boundary for
Virgin 6's dimension-candidate reports and the paths recorded inside them."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import web.scan_registry as scan_registry  # noqa: E402
from web.plane_artifact_registry import (  # noqa: E402
    PlaneArtifactRegistryError,
    resolve_contained_path,
    resolve_dimension_candidates_path,
)


class _TempProcessedRootTestCase(unittest.TestCase):
    """Monkeypatches scan_registry.PROCESSED_SCANS_ROOT (which
    plane_artifact_registry reads dynamically at call time, never a
    copied-at-import-time value) to an isolated temp directory."""

    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp_dir.name)
        self.processed_root = self.tmp_path / "scans" / "processed"
        self.processed_root.mkdir(parents=True)
        self._original_root = scan_registry.PROCESSED_SCANS_ROOT
        scan_registry.PROCESSED_SCANS_ROOT = self.processed_root.resolve()

    def tearDown(self):
        scan_registry.PROCESSED_SCANS_ROOT = self._original_root
        self._tmp_dir.cleanup()


class TestResolveDimensionCandidatesPath(_TempProcessedRootTestCase):
    def test_resolves_an_existing_report(self):
        report_path = self.processed_root / "barracks_cloud_dimension_candidates.json"
        report_path.write_text("{}")
        resolved = resolve_dimension_candidates_path("barracks_cloud")
        self.assertEqual(resolved, report_path.resolve())

    def test_raises_when_report_does_not_exist(self):
        with self.assertRaises(PlaneArtifactRegistryError):
            resolve_dimension_candidates_path("does_not_exist")

    def test_rejects_invalid_scan_name(self):
        with self.assertRaises(PlaneArtifactRegistryError):
            resolve_dimension_candidates_path("../../etc/passwd")

    def test_rejects_path_separators_in_name(self):
        with self.assertRaises(PlaneArtifactRegistryError):
            resolve_dimension_candidates_path("foo/bar")

    def test_does_not_find_a_report_for_a_different_scan_name(self):
        (self.processed_root / "other_scan_dimension_candidates.json").write_text("{}")
        with self.assertRaises(PlaneArtifactRegistryError):
            resolve_dimension_candidates_path("barracks_cloud")


class TestResolveContainedPath(_TempProcessedRootTestCase):
    def test_accepts_a_path_inside_the_processed_root(self):
        target = self.processed_root / "barracks_planes.json"
        target.write_text("{}")
        resolved = resolve_contained_path(str(target), "plane_detection_report_path")
        self.assertEqual(resolved, target.resolve())

    def test_accepts_a_nested_subdirectory_path(self):
        nested_dir = self.processed_root / "barracks_planes"
        nested_dir.mkdir()
        nested_file = nested_dir / "plane_00.ply"
        nested_file.write_bytes(b"not really a ply")
        resolved = resolve_contained_path(str(nested_dir), "planes_dir")
        self.assertEqual(resolved, nested_dir.resolve())

    def test_rejects_a_path_outside_the_processed_root(self):
        outside_file = self.tmp_path / "outside.json"
        outside_file.write_text("{}")
        with self.assertRaises(PlaneArtifactRegistryError):
            resolve_contained_path(str(outside_file), "plane_detection_report_path")

    def test_rejects_a_traversal_path_that_resolves_outside(self):
        traversal = str(self.processed_root / ".." / ".." / "etc" / "passwd")
        with self.assertRaises(PlaneArtifactRegistryError):
            resolve_contained_path(traversal, "plane_detection_report_path")

    def test_rejects_a_path_inside_an_original_scans_directory(self):
        # A contrived but legal path: still a descendant of
        # PROCESSED_SCANS_ROOT (so it passes the containment check), but
        # its own component sequence matches the scans/original
        # heuristic -- the second, independent check must still reject it.
        shadow_original = self.processed_root / "scans" / "original" / "report.json"
        shadow_original.parent.mkdir(parents=True)
        shadow_original.write_text("{}")
        with self.assertRaises(PlaneArtifactRegistryError):
            resolve_contained_path(str(shadow_original), "plane_detection_report_path")

    def test_rejects_a_nonexistent_path(self):
        with self.assertRaises(PlaneArtifactRegistryError):
            resolve_contained_path(str(self.processed_root / "missing.json"), "plane_detection_report_path")


if __name__ == "__main__":
    unittest.main()
