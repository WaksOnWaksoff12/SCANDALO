# SCANDALO — PyTorch / CUDA Installation Proposal (NOT YET EXECUTED)

**Status: proposal only. Nothing in this document has been installed.**
Per the explicit instruction "Do not install PyTorch in this execution
stage," this is a compatibility and isolation plan to review and approve
separately — no `pip install` of any kind has been run against the
project's existing `.venv`, and nothing below has touched it.

## 0. Why this is a separate document

The GTX desktop's existing `.venv` carries Open3D 0.20.0 / NumPy 2.5.5 /
Flask 3.1.3, verified working by the full 668-test Python suite (see the
Virgin 7 continuation report). PyTorch is a large, CUDA-specific
dependency with its own NumPy version constraints; installing it directly
into that same environment risks silently upgrading or downgrading NumPy
underneath Open3D and breaking a working baseline for no reason connected
to this task. The proposal below is built around **not** doing that.

## 1. Hardware/driver facts, verified this session

- GPU: NVIDIA GTX 1660 SUPER, 6 GB VRAM — Turing architecture,
  **compute capability sm_75**.
- Driver reports (via `nvidia-smi`) a maximum supported CUDA runtime of
  **13.3**. This is a ceiling, not a wheel version to match exactly: a
  PyTorch wheel built for a CUDA minor version *at or below* 13.3 is
  expected to run; a wheel built for a *higher* minor version (13.4,
  13.5) is not safely usable without first updating the driver.
- Confirmed via NVIDIA/PyTorch sources (web search, this session):
  **CUDA 13.x still supports Turing (sm_75)** — it is in fact the oldest
  architecture CUDA 13 still supports (Maxwell/Pascal/Volta were
  dropped in CUDA 13.0). CUDA 13 requires driver branch 580+; this
  machine's driver clears that easily. **No hardware compatibility
  blocker exists.**

## 2. Official PyTorch install matrix, verified live this session

Read directly from `pytorch.org/get-started/locally/` (not from
training-data memory, since that page changes):

- Latest stable: **PyTorch 2.16.0**, requires **Python 3.11+**. This
  machine's Python 3.12.10 qualifies.
- Windows pip wheel options currently offered: **CUDA 13.2, CUDA 13.4,
  CUDA 13.5, ROCm 10.2, or CPU**.
- Given the driver's 13.3 ceiling, **CUDA 13.2 is the correct, safe
  choice** — not "whichever is listed as latest," which the page's own
  generic hint ("often the latest CUDA version is better") could
  otherwise mislead toward on this specific machine.

Proposed command (not run):

```powershell
pip install torch --index-url https://download.pytorch.org/whl/cu132
```

Post-install verification (not run):

```powershell
python -c "import torch; print(torch.__version__); print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0))"
```

Expected output: a 2.16.x version string, `True`, and `NVIDIA GeForce
GTX 1660 SUPER`. If `torch.cuda.is_available()` is `False` despite a
successful install, the cu132 wheel and the driver's actual runtime
ceiling should be re-checked before assuming the GPU itself is at
fault.

## 3. Isolated-environment strategy (to avoid disturbing Open3D)

Proposed: a **second, separate virtual environment**, dedicated to
PyTorch/Ultralytics work, left out of git exactly like the existing
one:

```
D:\SCANDALO\.venv-ai\      (new, gitignored, Python 3.12.10)
```

- Created with the *same* Python 3.12.10 interpreter already in use, so
  no new Python installation is needed.
- Gets its own `requirements-ai.txt` (new file, not touched until
  approved), starting with just `torch` pinned to whatever 2.16.x
  resolves from the cu132 index — Ultralytics/YOLO itself is still not
  authorized and is intentionally not part of this proposal.
- The existing `.venv` (Open3D/NumPy/Flask, used by every `backend/`
  CLI and the Flask server) is never modified by this work. If a future
  stage genuinely needs both Open3D and PyTorch in the same process
  (e.g. 2D detections feeding back into Open3D geometry), that is a
  separate, explicitly-approved decision — not an assumption made here.
- Rationale: NumPy 2.5.5 (pinned for Open3D 0.20.0) and whatever NumPy
  version the `cu132` PyTorch wheel pulls in are not guaranteed to be
  the same pin. Keeping them in separate environments means a version
  mismatch there is a non-event instead of a regression in a verified
  working baseline.

## 4. What this proposal does not cover

- Installing Ultralytics/YOLO itself — separate approval, not requested
  yet.
- Downloading any pretrained weights.
- Any training or inference run.
- Any change to `.venv` (the existing Open3D environment) or to
  `requirements.txt`.

## 5. Next step

Awaiting approval to actually create `.venv-ai` and run the `cu132` pip
install inside it (not inside `.venv`), then run the verification
command in §2 and report the real `torch.__version__` /
`torch.cuda.is_available()` output here.
