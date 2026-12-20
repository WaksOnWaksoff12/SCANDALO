"""Tests for cli_validate_dataset.py.

Invokes the CLI as a real subprocess (matching actual usage), using
sys.executable rather than a hardcoded virtual-environment path, so
these tests are not tied to any one machine's venv directory name.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CLI_PATH = PROJECT_ROOT / "backend" / "cli_validate_dataset.py"

EXIT_OK = 0
EXIT_LOAD_ERROR = 1
EXIT_REPORT_ERROR = 2


def run_cli(args):
    cmd = [sys.executable, str(CLI_PATH)] + [str(a) for a in args]
    return subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=60)


class CliTestBase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.root = Path(self.tmpdir.name)

        self.classes_path = self.root / "classes.txt"
        self.classes_path.write_text("wall\ndoor\nwindow\n", encoding="utf-8")

    def _write_image_and_label(self, session: str, name: str, label_text: str = "0 0.5 0.5 0.2 0.2\n"):
        session_dir = self.root / session
        session_dir.mkdir(exist_ok=True)
        (session_dir / f"{name}.jpg").write_bytes(f"fake-image-{session}-{name}".encode())
        (session_dir / f"{name}.txt").write_text(label_text, encoding="utf-8")

    def _write_manifest(self, images: list) -> Path:
        manifest_path = self.root / "manifest.json"
        manifest_path.write_text(json.dumps({"images": images, "notes": "test fixture"}), encoding="utf-8")
        return manifest_path


class TestCliHappyPath(CliTestBase):
    def test_clean_manifest_exits_ok_and_reports_sessions(self):
        self._write_image_and_label("s1", "a")
        manifest_path = self._write_manifest(
            [{"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"}]
        )
        result = run_cli([manifest_path, "--classes", self.classes_path])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("Sessions: s1", result.stdout)

    def test_report_is_written_with_expected_shape(self):
        self._write_image_and_label("s1", "a")
        manifest_path = self._write_manifest(
            [{"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"}]
        )
        report_path = self.root / "report.json"
        result = run_cli([manifest_path, "--classes", self.classes_path, "--report", report_path])

        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertTrue(report_path.exists())
        with open(report_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertTrue(data["manifest_validation"]["is_clean"])
        self.assertEqual(data["manifest_validation"]["image_count"], 1)

    def test_report_refuses_overwrite_without_flag(self):
        self._write_image_and_label("s1", "a")
        manifest_path = self._write_manifest(
            [{"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"}]
        )
        report_path = self.root / "report.json"
        first = run_cli([manifest_path, "--classes", self.classes_path, "--report", report_path])
        self.assertEqual(first.returncode, EXIT_OK, msg=first.stderr)

        second = run_cli([manifest_path, "--classes", self.classes_path, "--report", report_path])
        self.assertEqual(second.returncode, EXIT_REPORT_ERROR, msg=second.stderr)

    def test_report_overwrite_flag_allows_replace(self):
        self._write_image_and_label("s1", "a")
        manifest_path = self._write_manifest(
            [{"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"}]
        )
        report_path = self.root / "report.json"
        run_cli([manifest_path, "--classes", self.classes_path, "--report", report_path])
        result = run_cli(
            [manifest_path, "--classes", self.classes_path, "--report", report_path, "--overwrite-report"]
        )
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)


class TestCliProblemDetection(CliTestBase):
    def test_missing_image_file_reported_in_output(self):
        manifest_path = self._write_manifest(
            [{"image_path": "s1/missing.jpg", "session_id": "s1", "label_path": None}]
        )
        result = run_cli([manifest_path, "--classes", self.classes_path])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("MISSING image files", result.stdout)

    def test_duplicate_image_content_reported(self):
        self._write_image_and_label("s1", "a")
        # Byte-identical content under a different name -> duplicate content.
        (self.root / "s1" / "dup.jpg").write_bytes((self.root / "s1" / "a.jpg").read_bytes())
        manifest_path = self._write_manifest(
            [
                {"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"},
                {"image_path": "s1/dup.jpg", "session_id": "s1", "label_path": None},
            ]
        )
        result = run_cli([manifest_path, "--classes", self.classes_path])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("DUPLICATE image content", result.stdout)

    def test_invalid_label_reported_in_output(self):
        self._write_image_and_label("s1", "a", label_text="99 0.5 0.5 0.2 0.2\n")
        manifest_path = self._write_manifest(
            [{"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"}]
        )
        result = run_cli([manifest_path, "--classes", self.classes_path])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("ISSUE in", result.stdout)

    def test_missing_manifest_file_exits_load_error(self):
        result = run_cli([self.root / "does_not_exist.json", "--classes", self.classes_path])
        self.assertEqual(result.returncode, EXIT_LOAD_ERROR)

    def test_missing_classes_file_exits_load_error(self):
        manifest_path = self._write_manifest([])
        result = run_cli([manifest_path, "--classes", self.root / "no_such_classes.txt"])
        self.assertEqual(result.returncode, EXIT_LOAD_ERROR)

    def test_empty_classes_file_exits_load_error(self):
        self.classes_path.write_text("", encoding="utf-8")
        manifest_path = self._write_manifest([])
        result = run_cli([manifest_path, "--classes", self.classes_path])
        self.assertEqual(result.returncode, EXIT_LOAD_ERROR)

    def test_bad_split_ratios_exits_load_error(self):
        manifest_path = self._write_manifest([])
        result = run_cli(
            [manifest_path, "--classes", self.classes_path, "--split-ratios", "0.5,0.5,0.5"]
        )
        self.assertEqual(result.returncode, EXIT_LOAD_ERROR)


class TestCliReadiness(CliTestBase):
    def test_readiness_status_appears_in_output(self):
        self._write_image_and_label("s1", "a")
        manifest_path = self._write_manifest(
            [{"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"}]
        )
        result = run_cli([manifest_path, "--classes", self.classes_path])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("Dataset readiness:", result.stdout)

    def test_readiness_is_written_into_report(self):
        self._write_image_and_label("s1", "a")
        manifest_path = self._write_manifest(
            [{"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"}]
        )
        report_path = self.root / "report.json"
        result = run_cli([manifest_path, "--classes", self.classes_path, "--report", report_path])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        with open(report_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertIn("readiness", data)
        self.assertIn(data["readiness"]["status"], ("not_ready", "ready_for_annotation", "ready_for_splitting"))


class TestCliStructureLevelSplitting(CliTestBase):
    def _write_session_metadata(self, name: str, session_id: str, structure_id) -> Path:
        meta_path = self.root / name
        meta_path.write_text(
            json.dumps(
                {
                    "session_id": session_id,
                    "source_description": "test fixture",
                    "structure_id": structure_id,
                }
            ),
            encoding="utf-8",
        )
        return meta_path

    def test_session_metadata_groups_sessions_sharing_a_structure(self):
        self._write_image_and_label("s1", "a")
        self._write_image_and_label("s2", "a")
        manifest_path = self._write_manifest(
            [
                {"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"},
                {"image_path": "s2/a.jpg", "session_id": "s2", "label_path": "s2/a.txt"},
            ]
        )
        meta1 = self._write_session_metadata("s1_meta.json", "s1", "building_A")
        meta2 = self._write_session_metadata("s2_meta.json", "s2", "building_A")
        result = run_cli(
            [
                manifest_path,
                "--classes",
                self.classes_path,
                "--session-metadata",
                meta1,
                "--session-metadata",
                meta2,
            ]
        )
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        # Only 1 distinct structure, covering 2 sessions -> single-structure warning.
        self.assertIn("1 distinct physical structure", result.stdout)

    def test_strict_structure_evaluation_fails_on_ambiguous_empty_identity(self):
        self._write_image_and_label("s1", "a")
        self._write_image_and_label("s2", "a")
        manifest_path = self._write_manifest(
            [
                {"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"},
                {"image_path": "s2/a.jpg", "session_id": "s2", "label_path": "s2/a.txt"},
            ]
        )
        meta1 = self._write_session_metadata("s1_meta.json", "s1", "building_A")
        # s2's structure_id is present but blank -- as unresolved as missing.
        meta2 = self._write_session_metadata("s2_meta.json", "s2", "")
        result = run_cli(
            [
                manifest_path,
                "--classes",
                self.classes_path,
                "--session-metadata",
                meta1,
                "--session-metadata",
                meta2,
                "--strict-structure-evaluation",
            ]
        )
        self.assertEqual(result.returncode, EXIT_LOAD_ERROR, msg=result.stdout + result.stderr)

    def test_strict_structure_evaluation_fails_on_unknown_identity(self):
        self._write_image_and_label("s1", "a")
        self._write_image_and_label("s2", "a")
        manifest_path = self._write_manifest(
            [
                {"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"},
                {"image_path": "s2/a.jpg", "session_id": "s2", "label_path": "s2/a.txt"},
            ]
        )
        meta1 = self._write_session_metadata("s1_meta.json", "s1", "building_A")
        # s2 has no --session-metadata entry at all -> unknown identity.
        result = run_cli(
            [
                manifest_path,
                "--classes",
                self.classes_path,
                "--session-metadata",
                meta1,
                "--strict-structure-evaluation",
            ]
        )
        self.assertEqual(result.returncode, EXIT_LOAD_ERROR, msg=result.stdout + result.stderr)

    def test_conflicting_structure_metadata_fails_cleanly(self):
        self._write_image_and_label("s1", "a")
        manifest_path = self._write_manifest(
            [{"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"}]
        )
        meta_a = self._write_session_metadata("s1_meta_a.json", "s1", "building_A")
        meta_b = self._write_session_metadata("s1_meta_b.json", "s1", "building_B")
        result = run_cli(
            [
                manifest_path,
                "--classes",
                self.classes_path,
                "--session-metadata",
                meta_a,
                "--session-metadata",
                meta_b,
            ]
        )
        self.assertEqual(result.returncode, EXIT_LOAD_ERROR, msg=result.stdout + result.stderr)

    def test_missing_session_metadata_sessions_noted_in_readiness(self):
        self._write_image_and_label("s1", "a")
        self._write_image_and_label("s2", "a")
        manifest_path = self._write_manifest(
            [
                {"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"},
                {"image_path": "s2/a.jpg", "session_id": "s2", "label_path": "s2/a.txt"},
            ]
        )
        meta1 = self._write_session_metadata("s1_meta.json", "s1", "building_A")
        result = run_cli(
            [manifest_path, "--classes", self.classes_path, "--session-metadata", meta1]
        )
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("s2", result.stdout)
        self.assertIn("NOTE:", result.stdout)

    def test_omitting_session_metadata_keeps_session_level_behavior(self):
        self._write_image_and_label("s1", "a")
        self._write_image_and_label("s2", "a")
        manifest_path = self._write_manifest(
            [
                {"image_path": "s1/a.jpg", "session_id": "s1", "label_path": "s1/a.txt"},
                {"image_path": "s2/a.jpg", "session_id": "s2", "label_path": "s2/a.txt"},
            ]
        )
        result = run_cli([manifest_path, "--classes", self.classes_path])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertNotIn("distinct physical structure", result.stdout)


class TestCliSingleSessionWarning(CliTestBase):
    def test_single_session_warning_appears_in_output(self):
        self._write_image_and_label("only_session", "a")
        manifest_path = self._write_manifest(
            [{"image_path": "only_session/a.jpg", "session_id": "only_session", "label_path": "only_session/a.txt"}]
        )
        result = run_cli([manifest_path, "--classes", self.classes_path])
        self.assertEqual(result.returncode, EXIT_OK, msg=result.stderr)
        self.assertIn("WARNING", result.stdout)


if __name__ == "__main__":
    unittest.main()
