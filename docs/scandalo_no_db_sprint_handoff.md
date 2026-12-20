# SCANDALO — No-DB Sprint: Continuation Handoff

**Read this before resuming. Written at a session handoff point (77%
context) immediately after Checkpoint 1 was committed and verified, and
before Checkpoint 2 was started.**

## 0. Resume instructions (read first)

1. Confirm you are in `D:\SCANDALO`.
2. Confirm the branch and commit match §1 below (`git status`,
   `git log --oneline -3`).
3. Read `CLAUDE.md` and `docs/virgin1_handoff.md` through
   `docs/virgin7_handoff.md` plus this document — do not start Checkpoint
   2 work without them.
4. Next task is **Checkpoint 2 (Virgin 8 GPU preparation)** — see §4.
   **`.venv-ai` already exists but contains only `pip`; no PyTorch
   install has completed in it.** See §4.1 for exactly what happened and
   what is still safe to do.
5. Everything here is on the feature branch, not `main`, and not pushed.
   Do not push or merge without the project owner's explicit review.

## 1. Git state at handoff

- Branch: `feature/scandalo-no-db-foundations`
- HEAD: `d993e65` ("Virgin 7 completion: dataset readiness status +
  strict structure CLI wiring")
- Branched from `main` at `07da5cd66feb9173ca2ed3fc83e738d99612f304`
  (the last pushed, reviewed GTX checkpoint).
- Working tree: clean except for this handoff document itself and a
  one-line `.gitignore` addition (`.venv-ai/`), both about to be
  committed together per the project owner's instruction to commit the
  handoff separately after review.
- `origin/main` is unchanged at `07da5cd...`. Nothing from this sprint
  has been pushed.

## 2. Checkpoint 1 — Virgin 7 completion (DONE, committed)

Added only what was missing from Virgin 7's existing modules; reused
their validation results rather than rebuilding any of them.

- **`backend/ai/dataset_readiness.py`** (new): composes manifest
  validation, annotation validation, split-plan warnings, and one new
  cross-check (sessions in a manifest with no `SessionMetadata` record
  at all) into one of three explicit statuses: `not_ready`,
  `ready_for_annotation`, `ready_for_splitting`. Describes structural
  preparation only — the module's own docstring and its tests both
  assert it never implies accuracy, training-readiness, or
  generalization.
- **`backend/cli_validate_dataset.py`**: new `--session-metadata`
  (repeatable) and `--strict-structure-evaluation` flags wire
  `ai.session_tracking.build_structure_map`/`SessionMetadata` into
  `ai.dataset_split.plan_leakage_safe_split`'s `structure_map`/
  `strict_evaluation`. The composed readiness status is now always
  printed and, with `--report`, written into the JSON report. Omitting
  `--session-metadata` reproduces the original session-level-only
  behavior exactly.
- A real bug was caught and fixed during this checkpoint: the first
  version of the CLI wiring deduplicated loaded `SessionMetadata` by
  `session_id` *before* calling `build_structure_map`, which would have
  silently hidden two files disagreeing about one session's
  `structure_id` instead of raising. Fixed by passing every loaded
  record (duplicates included) to `build_structure_map`.
- **`docs/virgin7_dataset_protocol.md`**: new §4.1 "Structure identity
  and dataset readiness checklist" documenting the above procedure.

### Six acceptance criteria — each with explicit test coverage

| # | Criterion | Test(s) |
|---|---|---|
| 1 | Readiness statuses describe technical preparation only, never accuracy/training-readiness/generalizability | `test_status_never_contains_accuracy_or_generalization_language`, module docstring |
| 2 | A single physical structure is never reported as supporting independent structure-level evaluation | `test_single_structure_never_implies_independent_evaluation` (dataset_readiness), `test_single_structure_dataset_goes_entirely_to_train` (dataset_split) |
| 3 | Conflicting session metadata → explicit error + failing CLI exit (not silent dedup) | `test_conflicting_structure_id_for_same_session_raises` (session_tracking), `test_conflicting_structure_metadata_fails_cleanly` (CLI) |
| 4 | Strict mode rejects missing *or* ambiguous (blank) structure identity | `test_unknown_identity_raises_in_strict_evaluation_mode`, `test_ambiguous_empty_string_identity_raises_in_strict_evaluation_mode` (dataset_split), `test_strict_structure_evaluation_fails_on_ambiguous_empty_identity` (CLI) |
| 5 | All existing manifests/CLI invocations remain backward-compatible | `test_omitting_structure_map_is_unchanged_from_session_level`, `test_omitting_session_metadata_keeps_session_level_behavior`, and the full pre-existing suite passing unmodified |
| 6 | Regression tests for the above | all of the above, run as part of the full suite below |

### Test results (verified this session, on this machine)

- **Full Python suite**: `690 passed, 25 skipped, 0 failed` (discovered
  via `python -m unittest discover -s backend/tests -p "test_*.py"`
  from `D:\SCANDALO`, using `.venv`).
- **Frontend**: `42/42` Vitest tests passed; `npm run build` succeeded
  cleanly (one pre-existing >500KB chunk-size advisory, not an error).
- Baseline before this checkpoint (i.e. right after the last pushed GTX
  commit `07da5cd`, before this feature branch existed) was
  `669 passed, 25 skipped`. Checkpoint 1 alone added +21 passing tests
  in two increments — +16 for the new readiness module and CLI wiring,
  then +5 more once the six acceptance criteria were checked explicitly
  and two gaps were closed with new tests — reconciled exactly against
  each diff as it landed. The number that matters going forward is the
  final **690 / 25 / 0**.

## 3. The four-checkpoint roadmap (for orientation)

1. **Virgin 7 completion** — DONE (§2).
2. **Virgin 8 preparation** — GPU/AI infrastructure, no real training.
   Not started; see §4.
3. **Virgin 10 geometry-only Magic Ruler** — frontend/backend
   measurement-workflow improvements, backend-authoritative geometry
   preserved. Not started.
4. **Virgin 11 dimensional-comparison foundation** — deterministic
   design-vs-scan comparison module, strict unit/tolerance handling. Not
   started.

(Virgin 9 is explicitly skipped per the project owner's instruction.)

## 4. Checkpoint 2 — Virgin 8 preparation (NOT STARTED, pending)

Scope, per the sprint instructions, once resumed:

- Use the isolated `.venv-ai` environment (§4.1) — never the existing
  `.venv` (Open3D/NumPy/Flask), which must stay untouched.
- Consult `docs/virgin7_pytorch_proposal.md` (already written, verified
  live against pytorch.org and NVIDIA sources in an earlier session) —
  it already identifies **`torch 2.16.0+cu132`** as the correct wheel:
  the GTX 1660 SUPER (Turing, sm_75) is still supported by CUDA 13.x,
  and the driver's reported "CUDA Version: 13.3" is a ceiling, not a
  version to match exactly — `cu132` (≤13.3) is safe; `cu134`/`cu135`
  are not, without a driver update first.
- Install the CUDA-enabled PyTorch build **only inside `.venv-ai`**.
- Confirm GPU detection with `torch.cuda.is_available()`.
- Execute an actual small CUDA tensor operation (not a mocked result).
- Verify CPU fallback explicitly (e.g. force `device="cpu"` and confirm
  it still works).
- Implement a lightweight, optional-dependency model/inference
  interface — PyTorch/Ultralytics must stay an optional import
  everywhere else in the codebase; the interface must return explicit,
  distinguishable "model unavailable" and "weights missing" outcomes
  rather than raising an opaque exception or silently returning nothing.
- Add tests using mock model outputs **clearly labeled as synthetic** —
  never presented as if they were a real inference result.
- Do **not** download real model weights or train YOLO.
- Do **not** install a system-wide CUDA toolkit or change GPU drivers —
  only the pip-installed, environment-local CUDA runtime that `torch`
  itself bundles.
- If any compatibility check fails, document the blocker in this file
  (or a successor) and move on to Checkpoint 3 rather than forcing an
  unsafe workaround.
- Commit tested source and documentation only.

### 4.1 Exactly what already happened with `.venv-ai` — read this first

- `.venv-ai/` was created this session (`D:\python.exe -m venv .venv-ai`,
  Python 3.12.10, the same interpreter `.venv` uses) and is now listed
  in `.gitignore` (it was not, initially — an untracked `.venv-ai/`
  showed up in `git status` before the fix; this is now corrected and
  committed with this handoff).
- A `pip install torch --index-url https://download.pytorch.org/whl/cu132`
  was started in `.venv-ai` and was **interrupted mid-download** (the
  569.7 MB `torch` wheel itself) when a mid-task instruction arrived
  telling this session not to begin Checkpoint 2.
- **Confirmed by re-running `pip list` in `.venv-ai` afterward: it
  contains only `pip`. No `torch`, no CUDA runtime packages, nothing
  else was installed.** The interrupted download left no partial
  package in `site-packages` — pip only installs after a wheel finishes
  downloading.
- `.venv` (the existing Open3D environment) was independently reconfirmed
  unchanged throughout (`numpy==2.5.5`, `open3d==0.20.0`, `Flask==3.1.3`,
  nothing else) — it was never touched by any of this.
- **Net effect: Checkpoint 2 has not actually started.** The empty
  `.venv-ai` directory can be reused as-is in the next session (no need
  to recreate it) — just re-run the same `pip install` command above, or
  delete and recreate it first if there is ever doubt about its state.

## 5. Checkpoint 3 — Virgin 10 geometry-only Magic Ruler (NOT STARTED)

Frontend/backend measurement-workflow improvements, once resumed:

- Preserve backend-authoritative geometric measurements — never
  duplicate measurement logic in JavaScript.
- Improve point-selection feedback and visible endpoints in the Three.js
  viewer.
- Better manual ruler visualization.
- Snap-mode and measurement-quality indicators, but only where the
  existing backend already supports them (Virgin 4's plane-snapping) —
  do not claim AI-assisted snapping, which does not exist.
- Undo/clear and measurement history in the UI.
- Clearly distinguish automatic plane candidates (Virgin 6) from
  human-confirmed measurements (Virgin 4) in the UI.
- Display unverified coordinate units prominently — Virgin 1–6 never
  established real-world units for the scan's coordinate system; the UI
  must not imply otherwise.
- Avoid measurement labels obscuring geometry.
- Preserve existing backend APIs and geometry behavior exactly.

## 6. Checkpoint 4 — Virgin 11 dimensional-comparison foundation (NOT STARTED)

A small, deterministic, well-tested engineering comparison module:

- Design-dimension records with source drawing/page/annotation
  references and explicit units.
- Scan-derived measurements with provenance.
- User-confirmed (never automatic) association between a design
  dimension and a scanned feature.
- Signed and absolute deviations, percentage deviations.
- User-provided (never default/automatic) engineering tolerance.
- PASS / FAIL / INDETERMINATE outcomes.
- JSON/CSV reporting.

**Scientific requirements** (non-negotiable, per CLAUDE.md §8 and this
sprint's explicit instructions):

- No default physical unit assumptions, ever.
- No automatic conversion of unverified scan coordinates into metres or
  millimetres.
- No automatic engineering tolerances — always user-provided.
- Reject or mark `INDETERMINATE` when scale, units, or feature
  association is unverified — never guess.
- Preserve uncertainty/evidence in the output.
- Never claim physical accuracy based on synthetic test fixtures.
- Use small synthetic fixtures for tests only; does not require the
  original `.db`; no speculative AI plan-reading.

## 7. Required scientific safeguards (apply across all remaining checkpoints)

- Never fabricate real scans, RGB images, annotations, camera poses, or
  physical measurements.
- Preserve Virgin 1–6 algorithms and their existing behavior/APIs
  exactly — additive interfaces only, never a breaking change to an
  existing caller.
- Keep `scans/`, `datasets/sessions/`, `datasets/manifests/`, and
  `datasets/splits/` excluded from Git (already enforced via
  `.gitignore`; verify this holds after any new file-writing code is
  added).
- Distinguish directly-observed geometry from algorithmically-derived
  geometry from AI-inferred/estimated geometry in any new output.
- Every readiness/comparison status must describe exactly what was
  checked — never imply more than that.

## 8. Environment details (GTX desktop, this machine)

- Machine name: `AZRAEL`. Project root: `D:\SCANDALO`.
- Python: 3.12.10 at `D:\python.exe` (base interpreter for both `.venv`
  and `.venv-ai`).
- `.venv` (existing, Open3D environment): `open3d==0.20.0`,
  `numpy==2.5.5`, `Flask==3.1.3`. CPU-only Open3D build; do not assume
  CUDA acceleration in it.
- `.venv-ai` (new, isolated, gitignored): currently bare (`pip` only) —
  see §4.1.
- GPU: NVIDIA GeForce GTX 1660 SUPER, 6144 MiB VRAM, Turing architecture
  (compute capability sm_75).
- Driver: 610.47, reporting a maximum supported CUDA runtime of **13.3**
  (`nvidia-smi`'s "CUDA Version" field — a ceiling, not a wheel version
  to match exactly).
- Node.js: 26.15.1 LTS (installed via `winget install OpenJS.NodeJS.LTS`
  earlier this sprint), npm 11.21.3. `website/` frontend: Vite 8.4.4,
  Vitest 5.1.2, three.js 0.187.0.
- PyTorch target, once Checkpoint 2 resumes: `torch 2.16.0+cu132` (see
  `docs/virgin7_pytorch_proposal.md` for the full compatibility
  reasoning) — confirmed available on the `cu132` index for this exact
  Python/platform combination (`pip index versions torch --index-url
  https://download.pytorch.org/whl/cu132` → `2.16.0+cu132` latest).

## 9. Known missing data (unchanged since the last checkpoint)

- No RTAB-Map `.db`, no raw RGB frames, no camera poses/intrinsics exist
  anywhere in this repository or on this machine. The original iPhone
  is temporarily unavailable; recovery is deferred and is the project
  owner's own action item (not something any session can perform).
- `scans/original/` and `scans/processed/` on this machine contain only
  `.gitkeep` — re-verified this sprint via a recursive filesystem
  search. All real Virgin 1–6 scan artifacts exist only on "the Aspire"
  (a different development machine); the exact file list and copy
  procedure is documented in `docs/virgin7_aspire_scan_restore.md`.
- `datasets/sessions/`, `datasets/manifests/`, `datasets/splits/` are
  likewise empty except `.gitkeep` — no real annotated images exist.
- Every test in this project (655 → 669 → 690 across this sprint) uses
  only tiny synthetic fixtures, never real data, per the project's
  standing rule that synthetic fixtures are for testing only and are
  never presented as training data or accuracy evidence.

## 10. Resuming in a fresh session — exact steps

1. `cd D:\SCANDALO`
2. `git status` — expect clean, on `feature/scandalo-no-db-foundations`.
3. `git log --oneline -3` — expect this handoff's commit at HEAD (see
   the resume summary below for its exact hash once committed).
4. Read this file in full, plus `docs/virgin7_pytorch_proposal.md`.
5. Proceed with Checkpoint 2 (§4), starting from `.venv-ai` already
   existing (confirm with `.venv-ai\Scripts\python.exe -m pip list` —
   expect only `pip`) rather than recreating it.
6. Keep committing in small, scoped, tested steps on the same feature
   branch, exactly as Checkpoint 1 did.
7. Do not push or merge to `main` without the project owner's explicit
   review and approval, at every step.
