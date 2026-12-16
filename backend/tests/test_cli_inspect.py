"""Tests for cli_inspect.py.

Most tests invoke the CLI as a real subprocess (matching actual usage) to
verify exit codes and stdout/stderr messages. One test imports the module
directly and monkeypatches Open3D's visualization call so --visualize can
be exercised without opening a real GUI window during automated testing;
the actual visual check is manual (see Stage 4 of the project plan).
"""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import open3d as o3d

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CLI_PATH = PROJECT_ROOT / "backend" / "cli_inspect.py"
PYTHON = PROJECT_ROOT / ".venv312" / "Scripts" / "python.exe"


def run_cli(args):
    cmd = [str(PYTHON), str(CLI_PATH)] + args
    return subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=60)


def _write_synthetic_box_obj(path: Path, width=1.0, height=2.0, depth=3.0):
    mesh = o3d.geometry.TriangleMesh.create_box(width=width, height=height, depth=depth)
    mesh.compute_vertex_normals()
    o3d.io.write_triangle_mesh(str(path), mesh)


class TestCliValidExecution(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.obj_path = self.tmp_path / "box.obj"
        _write_synthetic_box_obj(self.obj_path)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_prints_summary_and_exits_zero(self):
        result = run_cli([str(self.obj_path)])
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("Geometry type: mesh", result.stdout)
        self.assertIn("Vertices", result.stdout)
        self.assertIn("unverified", result.stdout)

    def test_does_not_open_a_window_by_default(self):
        # A real GUI window would block until closed; the subprocess
        # finishing within the timeout confirms none was opened.
        result = run_cli([str(self.obj_path)])
        self.assertEqual(result.returncode, 0, msg=result.stderr)


class TestCliInvalidPaths(unittest.TestCase):
    def test_missing_file_exits_nonzero_with_message(self):
        result = run_cli(["does_not_exist.obj"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Error", result.stderr)

    def test_unsupported_format_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_file = Path(tmp) / "scan.txt"
            bad_file.write_text("not a scan")
            result = run_cli([str(bad_file)])
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Error", result.stderr)

    def test_missing_argument_exits_nonzero(self):
        result = run_cli([])
        self.assertNotEqual(result.returncode, 0)


class TestCliReportGeneration(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.obj_path = self.tmp_path / "box.obj"
        _write_synthetic_box_obj(self.obj_path)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_report_flag_writes_valid_json(self):
        report_path = self.tmp_path / "report.json"
        result = run_cli([str(self.obj_path), "--report", str(report_path)])

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertTrue(report_path.exists())
        with open(report_path) as f:
            data = json.load(f)
        self.assertEqual(data["metadata"]["geometry_type"], "mesh")

    def test_report_flag_refuses_overwrite_without_flag(self):
        report_path = self.tmp_path / "report.json"
        first = run_cli([str(self.obj_path), "--report", str(report_path)])
        self.assertEqual(first.returncode, 0, msg=first.stderr)

        second = run_cli([str(self.obj_path), "--report", str(report_path)])
        self.assertNotEqual(second.returncode, 0)
        self.assertIn("Error", second.stderr)

    def test_report_overwrite_flag_allows_replace(self):
        report_path = self.tmp_path / "report.json"
        run_cli([str(self.obj_path), "--report", str(report_path)])

        second = run_cli(
            [str(self.obj_path), "--report", str(report_path), "--overwrite-report"]
        )
        self.assertEqual(second.returncode, 0, msg=second.stderr)


class TestCliPathsWithSpaces(unittest.TestCase):
    def test_handles_scan_path_and_report_path_with_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            dir_with_space = Path(tmp) / "scan folder with spaces"
            dir_with_space.mkdir()
            obj_path = dir_with_space / "my scan file.obj"
            _write_synthetic_box_obj(obj_path, width=1, height=1, depth=1)

            report_path = dir_with_space / "my report.json"
            result = run_cli([str(obj_path), "--report", str(report_path)])

            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertTrue(report_path.exists())


class TestCliVisualizeFlagRouting(unittest.TestCase):
    """--visualize must reach Open3D's viewer call. The call itself is
    monkeypatched so no GUI window actually opens during automated tests."""

    def test_visualize_flag_triggers_draw_geometries_call(self):
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        import cli_inspect

        importlib.reload(cli_inspect)

        calls = []
        original = cli_inspect.o3d.visualization.draw_geometries
        cli_inspect.o3d.visualization.draw_geometries = lambda *a, **k: calls.append((a, k))
        try:
            with tempfile.TemporaryDirectory() as tmp:
                obj_path = Path(tmp) / "box.obj"
                _write_synthetic_box_obj(obj_path, width=1, height=1, depth=1)

                exit_code = cli_inspect.run([str(obj_path), "--visualize"])
        finally:
            cli_inspect.o3d.visualization.draw_geometries = original

        self.assertEqual(exit_code, cli_inspect.EXIT_OK)
        self.assertEqual(len(calls), 1)


class TestPrepareMeshForVisualization(unittest.TestCase):
    """Regression tests for the fix to the reported texture-rendering bug:
    Open3D's legacy draw_geometries()/Visualizer only samples
    mesh.textures[0], regardless of triangle_material_ids. A mesh whose
    real texture sits at a later index (as Open3D's own OBJ reader can
    produce) renders flat gray in the legacy viewer even though the
    texture and UVs loaded correctly -- prepare_mesh_for_visualization()
    must compact such a mesh so the legacy viewer can display it."""

    def setUp(self):
        sys.path.insert(0, str(PROJECT_ROOT / "backend"))
        import cli_inspect

        importlib.reload(cli_inspect)
        self.cli_inspect = cli_inspect

    def _mesh_with_two_textures(self, material_id_for_all_triangles: int):
        mesh = o3d.geometry.TriangleMesh.create_box(width=1.0, height=1.0, depth=1.0)
        placeholder = o3d.geometry.Image(np.zeros((0, 0, 3), dtype=np.uint8))
        real_texture = o3d.geometry.Image(
            np.full((2, 2, 3), 200, dtype=np.uint8)
        )
        mesh.textures = [placeholder, real_texture]
        mesh.triangle_material_ids = o3d.utility.IntVector(
            [material_id_for_all_triangles] * len(mesh.triangles)
        )
        return mesh

    def test_compacts_real_texture_to_index_zero(self):
        mesh = self._mesh_with_two_textures(material_id_for_all_triangles=1)

        result = self.cli_inspect.prepare_mesh_for_visualization(mesh)

        self.assertEqual(len(result.textures), 1)
        np.testing.assert_array_equal(np.asarray(result.textures[0]), np.full((2, 2, 3), 200))
        self.assertEqual(set(result.triangle_material_ids), {0})

    def test_does_not_mutate_the_original_mesh(self):
        mesh = self._mesh_with_two_textures(material_id_for_all_triangles=1)

        self.cli_inspect.prepare_mesh_for_visualization(mesh)

        self.assertEqual(len(mesh.textures), 2)
        self.assertEqual(set(mesh.triangle_material_ids), {1})

    def test_mesh_already_using_index_zero_returned_unchanged(self):
        mesh = self._mesh_with_two_textures(material_id_for_all_triangles=0)

        result = self.cli_inspect.prepare_mesh_for_visualization(mesh)

        self.assertIs(result, mesh)

    def test_single_texture_mesh_returned_unchanged(self):
        mesh = o3d.geometry.TriangleMesh.create_box(width=1.0, height=1.0, depth=1.0)
        mesh.textures = [o3d.geometry.Image(np.full((2, 2, 3), 50, dtype=np.uint8))]
        mesh.triangle_material_ids = o3d.utility.IntVector([0] * len(mesh.triangles))

        result = self.cli_inspect.prepare_mesh_for_visualization(mesh)

        self.assertIs(result, mesh)

    def test_untextured_mesh_returned_unchanged(self):
        mesh = o3d.geometry.TriangleMesh.create_box(width=1.0, height=1.0, depth=1.0)
        result = self.cli_inspect.prepare_mesh_for_visualization(mesh)
        self.assertIs(result, mesh)

    def test_point_cloud_returned_unchanged(self):
        cloud = o3d.geometry.PointCloud()
        cloud.points = o3d.utility.Vector3dVector(np.array([[0.0, 0.0, 0.0]]))

        result = self.cli_inspect.prepare_mesh_for_visualization(cloud)

        self.assertIs(result, cloud)


if __name__ == "__main__":
    unittest.main()
