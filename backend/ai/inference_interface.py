"""Optional-dependency PyTorch inference interface (Virgin 8, Checkpoint 2).

torch is NOT a hard dependency of this project. Every other module in
this codebase must keep working with only the main .venv (Open3D/NumPy/
Flask) installed -- torch lives exclusively in the separate, gitignored
.venv-ai environment (see docs/virgin7_pytorch_proposal.md). This module
is the one place that imports torch, and it does so defensively: an
absent torch must become an explicit, distinguishable status, never an
ImportError bubbling up through unrelated code, and never a silently
empty result that a caller could mistake for "the model ran and found
nothing."

This module does NOT ship a trained model, a model architecture, or any
pretrained weights. No real detector exists in this project yet --
Checkpoint 2's scope is explicitly limited to GPU/environment
preparation and this status-reporting plumbing (see
docs/scandalo_no_db_sprint_handoff.md section 4). `MockInferenceBackend`
below exists for tests only; every result it returns is labeled
`is_synthetic=True` and carries an explicit note that it is not a real
inference result, per CLAUDE.md section 5's requirement to distinguish
observed geometry from AI-inferred/estimated results and never present
a synthetic output as verified.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Union

try:
    import torch  # type: ignore

    _TORCH_IMPORT_ERROR: Optional[str] = None
except ImportError as exc:  # pragma: no cover - only hit when torch truly absent
    torch = None  # type: ignore
    _TORCH_IMPORT_ERROR = str(exc)

# --- Model-load statuses -----------------------------------------------

# torch itself could not be imported in this interpreter (e.g. running
# under the main .venv, not .venv-ai). Not an error to raise -- most of
# this codebase is expected to run without torch at all.
MODEL_UNAVAILABLE = "model_unavailable"

# torch is importable, but no weights file exists at the given path.
# This project never downloads or fabricates weights, so this is the
# expected status until a real weights file is deliberately provided.
WEIGHTS_MISSING = "weights_missing"

# A weights file existed and the loader returned an object, but that
# object does not implement the `.run()` backend protocol this module
# expects. Distinguished from WEIGHTS_MISSING/MODEL_UNAVAILABLE so a
# caller never has to guess which precondition failed.
INVALID_BACKEND = "invalid_backend"

# The loader succeeded and returned a usable backend (one with a
# `.run()` method). Checkpoint 2 ships no real backend that reaches this
# status in production -- it is exercised by tests via a mock loader.
LOADED = "loaded"

VALID_LOAD_STATUSES = (MODEL_UNAVAILABLE, WEIGHTS_MISSING, INVALID_BACKEND, LOADED)

# --- Inference-run statuses ----------------------------------------------

# Mirrors a propagated load status (see run_inference below): a run
# never returns an empty detection list to mean "no model."
# Synthetic-only status: this result came from MockInferenceBackend and
# must never be presented as a real inference result.
SYNTHETIC = "synthetic"

VALID_RUN_STATUSES = (MODEL_UNAVAILABLE, WEIGHTS_MISSING, INVALID_BACKEND, SYNTHETIC)


def torch_is_available() -> bool:
    """True only if `import torch` actually succeeded in this interpreter."""
    return torch is not None


def torch_import_error() -> Optional[str]:
    """The ImportError message, if torch_is_available() is False; else None."""
    return _TORCH_IMPORT_ERROR


def cuda_is_available() -> bool:
    """False whenever torch itself is unavailable here -- never raises."""
    if not torch_is_available():
        return False
    return bool(torch.cuda.is_available())


@dataclass
class ModelLoadResult:
    status: str
    weights_path: Optional[str] = None
    detail: str = ""
    backend: object = None  # only set when status == LOADED; never serialized

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "weights_path": self.weights_path,
            "detail": self.detail,
            "backend_loaded": self.backend is not None,
        }


def load_model(
    weights_path: Optional[Union[str, Path]],
    loader: Optional[Callable[[Union[str, Path]], object]] = None,
) -> ModelLoadResult:
    """Attempt to load an inference backend from `weights_path`.

    Returns an explicit status instead of raising, so a caller can tell
    apart "torch is not installed here" from "torch is here but the
    weights file does not exist" from "the loaded object isn't a usable
    backend" from "it loaded." Never downloads or invents a weights
    file: a missing path is reported as WEIGHTS_MISSING, nothing more.

    `loader`, if given, is called as `loader(weights_path)` and must
    return a backend object implementing `.run()`. It exists so tests
    can substitute a fast, synthetic loader without a real weights file
    or a real model architecture -- production code has no real loader
    to pass yet (Checkpoint 2 ships no trained model), so omitting it
    simply means every real `weights_path` will hit WEIGHTS_MISSING
    unless a genuine loader is supplied by a future checkpoint.
    """
    if not torch_is_available():
        return ModelLoadResult(
            status=MODEL_UNAVAILABLE,
            weights_path=str(weights_path) if weights_path else None,
            detail=f"torch is not importable in this environment: {_TORCH_IMPORT_ERROR}",
        )

    if weights_path is None or not Path(weights_path).is_file():
        return ModelLoadResult(
            status=WEIGHTS_MISSING,
            weights_path=str(weights_path) if weights_path else None,
            detail=(
                "No weights file was found at the given path. This project does not "
                "download or bundle pretrained weights."
            ),
        )

    if loader is None:
        return ModelLoadResult(
            status=WEIGHTS_MISSING,
            weights_path=str(weights_path),
            detail=(
                "A weights file exists, but no real model loader is implemented yet "
                "(Checkpoint 2 ships no trained model). Supply `loader` explicitly."
            ),
        )

    backend = loader(weights_path)
    if not hasattr(backend, "run") or not callable(getattr(backend, "run")):
        return ModelLoadResult(
            status=INVALID_BACKEND,
            weights_path=str(weights_path),
            detail="loader() returned an object with no callable .run() method.",
        )

    return ModelLoadResult(status=LOADED, weights_path=str(weights_path), backend=backend)


@dataclass
class Detection:
    """One detected box. `is_synthetic=True` means it came from a mock
    backend for testing and must never be presented as a real result."""

    class_id: int
    confidence: float
    bbox_xyxy: List[float]
    is_synthetic: bool

    def to_dict(self) -> dict:
        return {
            "class_id": self.class_id,
            "confidence": self.confidence,
            "bbox_xyxy": list(self.bbox_xyxy),
            "is_synthetic": self.is_synthetic,
        }


@dataclass
class InferenceRunResult:
    status: str
    detections: List[Detection] = field(default_factory=list)
    detail: str = ""

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "detections": [d.to_dict() for d in self.detections],
            "detail": self.detail,
        }


def run_inference(load_result: ModelLoadResult, *args, **kwargs) -> InferenceRunResult:
    """Run inference given an already-attempted ModelLoadResult.

    If loading did not succeed, this *propagates* that exact status
    with an empty detection list and the same `detail` -- a caller must
    not confuse "no detections because the model never loaded" with
    "no detections because the model ran and found nothing."
    """
    if load_result.status != LOADED:
        return InferenceRunResult(status=load_result.status, detections=[], detail=load_result.detail)

    return load_result.backend.run(*args, **kwargs)


class MockInferenceBackend:
    """Test-only backend. Every result is labeled `is_synthetic=True` and
    carries status SYNTHETIC. Must never be used outside backend/tests/
    and never be wired into production code -- it exists purely so this
    module's load/run status plumbing can be exercised end-to-end
    without a real model, real weights, or Ultralytics installed.
    """

    def __init__(self, canned_detections: Optional[List[Detection]] = None):
        if canned_detections is None:
            canned_detections = [
                Detection(
                    class_id=0,
                    confidence=0.91,
                    bbox_xyxy=[10.0, 10.0, 50.0, 80.0],
                    is_synthetic=True,
                )
            ]
        self._canned = canned_detections

    def run(self, *args, **kwargs) -> InferenceRunResult:
        return InferenceRunResult(
            status=SYNTHETIC,
            detections=list(self._canned),
            detail="Synthetic mock output for testing only -- not a real model inference result.",
        )
