"""Tests for ai.inference_interface.

These tests must pass whether or not torch is actually installed in the
interpreter running the suite -- the project's main .venv (used by the
full regression suite) deliberately does not have torch; only the
isolated .venv-ai does (see docs/virgin7_pytorch_proposal.md). Tests
that need to exercise the "torch available" branches therefore
monkeypatch the module's own `torch` reference rather than relying on
the real environment, so this file's result is identical either way.

Every detection produced anywhere in this file is synthetic test data
from MockInferenceBackend, never a real inference result -- see the
module docstring in ai.inference_interface for why that distinction is
asserted explicitly below, not just assumed.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai import inference_interface as ii  # noqa: E402


class _FakeTorchModule:
    """Stand-in for the real `torch` module, used only to simulate
    "torch is importable" without requiring it actually be installed."""

    class cuda:  # noqa: N801 - mirrors torch.cuda's attribute access
        _available = False

        @staticmethod
        def is_available():
            return _FakeTorchModule.cuda._available


class TestTorchAvailability(unittest.TestCase):
    def setUp(self):
        self._real_torch = ii.torch
        self._real_error = ii._TORCH_IMPORT_ERROR

    def tearDown(self):
        ii.torch = self._real_torch
        ii._TORCH_IMPORT_ERROR = self._real_error

    def test_torch_unavailable_reports_false_and_error(self):
        ii.torch = None
        ii._TORCH_IMPORT_ERROR = "simulated: No module named 'torch'"
        self.assertFalse(ii.torch_is_available())
        self.assertEqual(ii.torch_import_error(), "simulated: No module named 'torch'")

    def test_cuda_unavailable_when_torch_missing_never_raises(self):
        ii.torch = None
        self.assertFalse(ii.cuda_is_available())

    def test_cuda_reflects_fake_torch_when_present(self):
        ii.torch = _FakeTorchModule
        _FakeTorchModule.cuda._available = True
        self.assertTrue(ii.torch_is_available())
        self.assertTrue(ii.cuda_is_available())
        _FakeTorchModule.cuda._available = False
        self.assertFalse(ii.cuda_is_available())


class TestLoadModel(unittest.TestCase):
    def setUp(self):
        self._real_torch = ii.torch
        self._real_error = ii._TORCH_IMPORT_ERROR

    def tearDown(self):
        ii.torch = self._real_torch
        ii._TORCH_IMPORT_ERROR = self._real_error

    def test_model_unavailable_when_torch_missing(self):
        ii.torch = None
        ii._TORCH_IMPORT_ERROR = "simulated absence"
        result = ii.load_model("anything.pt", loader=lambda p: ii.MockInferenceBackend())
        self.assertEqual(result.status, ii.MODEL_UNAVAILABLE)
        self.assertIn("simulated absence", result.detail)
        self.assertIsNone(result.backend)

    def test_weights_missing_when_path_is_none(self):
        ii.torch = _FakeTorchModule
        result = ii.load_model(None)
        self.assertEqual(result.status, ii.WEIGHTS_MISSING)
        self.assertIsNone(result.weights_path)

    def test_weights_missing_when_file_does_not_exist(self):
        ii.torch = _FakeTorchModule
        result = ii.load_model("D:/definitely/not/a/real/weights.pt")
        self.assertEqual(result.status, ii.WEIGHTS_MISSING)
        self.assertIn("does not download or bundle", result.detail)

    def test_weights_missing_when_file_exists_but_no_loader_given(self):
        ii.torch = _FakeTorchModule
        with tempfile.NamedTemporaryFile(suffix=".pt", delete=False) as f:
            f.write(b"not a real checkpoint")
            path = f.name
        try:
            result = ii.load_model(path)
            self.assertEqual(result.status, ii.WEIGHTS_MISSING)
            self.assertIn("no real model loader is implemented", result.detail)
        finally:
            Path(path).unlink()

    def test_invalid_backend_when_loader_returns_non_backend(self):
        ii.torch = _FakeTorchModule
        with tempfile.NamedTemporaryFile(suffix=".pt", delete=False) as f:
            f.write(b"not a real checkpoint")
            path = f.name
        try:
            result = ii.load_model(path, loader=lambda p: object())
            self.assertEqual(result.status, ii.INVALID_BACKEND)
            self.assertIsNone(result.backend)
        finally:
            Path(path).unlink()

    def test_loaded_when_loader_returns_valid_backend(self):
        ii.torch = _FakeTorchModule
        with tempfile.NamedTemporaryFile(suffix=".pt", delete=False) as f:
            f.write(b"not a real checkpoint")
            path = f.name
        try:
            result = ii.load_model(path, loader=lambda p: ii.MockInferenceBackend())
            self.assertEqual(result.status, ii.LOADED)
            self.assertIsNotNone(result.backend)
            self.assertEqual(result.weights_path, path)
        finally:
            Path(path).unlink()


class TestRunInference(unittest.TestCase):
    def test_propagates_model_unavailable_without_raising(self):
        load_result = ii.ModelLoadResult(status=ii.MODEL_UNAVAILABLE, detail="torch missing")
        run_result = ii.run_inference(load_result)
        self.assertEqual(run_result.status, ii.MODEL_UNAVAILABLE)
        self.assertEqual(run_result.detections, [])
        self.assertEqual(run_result.detail, "torch missing")

    def test_propagates_weights_missing_without_raising(self):
        load_result = ii.ModelLoadResult(status=ii.WEIGHTS_MISSING, detail="no file")
        run_result = ii.run_inference(load_result)
        self.assertEqual(run_result.status, ii.WEIGHTS_MISSING)
        self.assertEqual(run_result.detections, [])

    def test_propagates_invalid_backend_without_raising(self):
        load_result = ii.ModelLoadResult(status=ii.INVALID_BACKEND, detail="no .run()")
        run_result = ii.run_inference(load_result)
        self.assertEqual(run_result.status, ii.INVALID_BACKEND)
        self.assertEqual(run_result.detections, [])

    def test_calls_backend_run_when_loaded(self):
        backend = ii.MockInferenceBackend()
        load_result = ii.ModelLoadResult(status=ii.LOADED, backend=backend)
        run_result = ii.run_inference(load_result)
        self.assertEqual(run_result.status, ii.SYNTHETIC)
        self.assertTrue(len(run_result.detections) >= 1)
        self.assertTrue(all(d.is_synthetic for d in run_result.detections))


class TestMockInferenceBackend(unittest.TestCase):
    def test_default_output_is_labeled_synthetic(self):
        backend = ii.MockInferenceBackend()
        result = backend.run()
        self.assertEqual(result.status, ii.SYNTHETIC)
        self.assertTrue(result.detections)
        for detection in result.detections:
            self.assertTrue(detection.is_synthetic)
        self.assertIn("not a real model inference result", result.detail)

    def test_custom_canned_detections_are_still_labeled_synthetic(self):
        custom = [ii.Detection(class_id=3, confidence=0.5, bbox_xyxy=[0.0, 0.0, 1.0, 1.0], is_synthetic=True)]
        backend = ii.MockInferenceBackend(canned_detections=custom)
        result = backend.run()
        self.assertEqual(result.detections, custom)
        self.assertEqual(result.status, ii.SYNTHETIC)

    def test_detection_to_dict_round_trips_fields(self):
        detection = ii.Detection(class_id=1, confidence=0.75, bbox_xyxy=[1.0, 2.0, 3.0, 4.0], is_synthetic=True)
        as_dict = detection.to_dict()
        self.assertEqual(as_dict["class_id"], 1)
        self.assertEqual(as_dict["confidence"], 0.75)
        self.assertEqual(as_dict["bbox_xyxy"], [1.0, 2.0, 3.0, 4.0])
        self.assertTrue(as_dict["is_synthetic"])


class TestStatusConstants(unittest.TestCase):
    def test_load_statuses_are_all_distinct(self):
        self.assertEqual(len(set(ii.VALID_LOAD_STATUSES)), len(ii.VALID_LOAD_STATUSES))

    def test_run_statuses_are_all_distinct(self):
        self.assertEqual(len(set(ii.VALID_RUN_STATUSES)), len(ii.VALID_RUN_STATUSES))

    def test_synthetic_is_not_an_available_load_status(self):
        # SYNTHETIC only ever comes from a run, never from load_model --
        # a caller should never see "loaded" and "synthetic" confused.
        self.assertNotIn(ii.SYNTHETIC, ii.VALID_LOAD_STATUSES)


if __name__ == "__main__":
    unittest.main()
