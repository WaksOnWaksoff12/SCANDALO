"""Tests for web.scan_registry -- the allowlist boundary for which scan
files the Virgin 5 backend API may ever serve."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import web.scan_registry as scan_registry  # noqa: E402
from web.scan_registry import (  # noqa: E402
    ScanRegistryError,
    list_available_scans,
    resolve_scan_path,
    validate_scan_name,
)

_REAL_PROCESSED_ROOT = scan_registry.PROCESSED_SCANS_ROOT
_REAL_BARRACKS_CLOUD = _REAL_PROCESSED_ROOT / "barracks_cloud.ply"


class TestValidateScanName(unittest.TestCase):
    def test_accepts_simple_identifier(self):
        self.assertEqual(validate_scan_name("barracks_cloud"), "barracks_cloud")

    def test_accepts_hyphen_and_digits(self):
        self.assertEqual(validate_scan_name("scan-01"), "scan-01")

    def test_rejects_path_traversal(self):
        with self.assertRaises(ScanRegistryError):
            validate_scan_name("../../etc/passwd")

    def test_rejects_forward_slash(self):
        with self.assertRaises(ScanRegistryError):
            validate_scan_name("foo/bar")

    def test_rejects_backslash(self):
        with self.assertRaises(ScanRegistryError):
            validate_scan_name("foo\\bar")

    def test_rejects_dot_dot(self):
        with self.assertRaises(ScanRegistryError):
            validate_scan_name("..")

    def test_rejects_empty_string(self):
        with self.assertRaises(ScanRegistryError):
            validate_scan_name("")

    def test_rejects_space(self):
        with self.assertRaises(ScanRegistryError):
            validate_scan_name("foo bar")

    def test_rejects_null_byte(self):
        with self.assertRaises(ScanRegistryError):
            validate_scan_name("foo\x00bar")

    def test_rejects_non_string(self):
        with self.assertRaises(ScanRegistryError):
            validate_scan_name(123)  # type: ignore[arg-type]

    def test_rejects_overly_long_name(self):
        with self.assertRaises(ScanRegistryError):
            validate_scan_name("a" * 200)


class _TempProcessedRootTestCase(unittest.TestCase):
    """Monkeypatches PROCESSED_SCANS_ROOT to an isolated temp directory so
    these tests never touch the real scans/processed/ or scans/original/
    directories."""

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


class TestListAvailableScans(_TempProcessedRootTestCase):
    def test_empty_directory_returns_empty_list(self):
        self.assertEqual(list_available_scans(), [])

    def test_missing_directory_returns_empty_list(self):
        scan_registry.PROCESSED_SCANS_ROOT = self.tmp_path / "does_not_exist"
        self.assertEqual(list_available_scans(), [])

    def test_lists_ply_files_with_sizes(self):
        ply_path = self.processed_root / "sample_cloud.ply"
        ply_path.write_bytes(b"fake ply bytes")
        scans = list_available_scans()
        self.assertEqual(len(scans), 1)
        self.assertEqual(scans[0].name, "sample_cloud")
        self.assertEqual(scans[0].size_bytes, len(b"fake ply bytes"))

    def test_ignores_non_ply_files(self):
        (self.processed_root / "report.json").write_text("{}")
        self.assertEqual(list_available_scans(), [])

    def test_ignores_files_in_subdirectories(self):
        subdir = self.processed_root / "barracks_planes"
        subdir.mkdir()
        (subdir / "plane_00.ply").write_bytes(b"fake")
        self.assertEqual(list_available_scans(), [])

    def test_ignores_unsafe_names(self):
        (self.processed_root / "has space.ply").write_bytes(b"fake")
        self.assertEqual(list_available_scans(), [])

    def test_results_sorted_by_name(self):
        (self.processed_root / "b_cloud.ply").write_bytes(b"x")
        (self.processed_root / "a_cloud.ply").write_bytes(b"x")
        names = [scan.name for scan in list_available_scans()]
        self.assertEqual(names, ["a_cloud", "b_cloud"])


class TestResolveScanPath(_TempProcessedRootTestCase):
    def test_resolves_existing_scan(self):
        ply_path = self.processed_root / "sample_cloud.ply"
        ply_path.write_bytes(b"fake ply bytes")
        resolved = resolve_scan_path("sample_cloud")
        self.assertEqual(resolved, ply_path.resolve())

    def test_missing_scan_raises(self):
        with self.assertRaises(ScanRegistryError):
            resolve_scan_path("does_not_exist")

    def test_rejects_invalid_name_before_touching_filesystem(self):
        with self.assertRaises(ScanRegistryError):
            resolve_scan_path("../../../etc/passwd")

    def test_cannot_escape_via_subdirectory_file(self):
        # A scan "in" a subdirectory is never resolvable by this API, even
        # though validate_scan_name alone would accept the bare name.
        subdir = self.processed_root / "barracks_planes"
        subdir.mkdir()
        (subdir / "plane_00.ply").write_bytes(b"fake")
        with self.assertRaises(ScanRegistryError):
            resolve_scan_path("plane_00")

    def test_rejects_symlink_escaping_processed_root(self):
        outside_dir = self.tmp_path / "outside"
        outside_dir.mkdir()
        secret_file = outside_dir / "secret.ply"
        secret_file.write_bytes(b"should never be reachable")

        link_path = self.processed_root / "escape.ply"
        try:
            link_path.symlink_to(secret_file)
        except OSError:
            self.skipTest("Creating filesystem symlinks is not permitted in this environment.")

        with self.assertRaises(ScanRegistryError):
            resolve_scan_path("escape")


@unittest.skipUnless(
    _REAL_BARRACKS_CLOUD.exists(),
    "Real processed scan 'scans/processed/barracks_cloud.ply' not present locally.",
)
class TestRealScanRegistry(unittest.TestCase):
    """Guarded integration test against this project's own real,
    already-processed scan output -- never against scans/original/."""

    def test_real_barracks_cloud_is_listed(self):
        names = [scan.name for scan in list_available_scans()]
        self.assertIn("barracks_cloud", names)

    def test_real_barracks_cloud_resolves(self):
        resolved = resolve_scan_path("barracks_cloud")
        self.assertEqual(resolved, _REAL_BARRACKS_CLOUD.resolve())

    def test_real_original_scan_is_never_reachable_by_any_name(self):
        original_dir = scan_registry.PROJECT_ROOT / "scans" / "original"
        if not original_dir.is_dir():
            self.skipTest("scans/original/ not present locally.")
        for original_file in original_dir.glob("*"):
            if original_file.is_file():
                with self.assertRaises(ScanRegistryError):
                    resolve_scan_path(original_file.stem)


if __name__ == "__main__":
    unittest.main()
