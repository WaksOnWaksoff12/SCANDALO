# SCANDALO — No-DB Sprint: Continuation Handoff

**Read this before resuming. Originally written at a session handoff
point (77% context) immediately after Checkpoint 1 was committed and
verified, before Checkpoint 2 was started. Updated after Checkpoint 2
(Virgin 8 GPU preparation) was completed, tested, and committed — see
§4. Updated again after Checkpoint 3 (Virgin 10 geometry-only Magic
Ruler) was completed, tested, and committed — see §5. Updated again
after Checkpoint 4 (Virgin 11 dimensional-comparison foundation) was
completed, tested, and committed — see §6 and `docs/virgin11_handoff.md`.
Updated again after the final four-checkpoint integration review (two
genuine defects found, fixed, and committed) — see §6b. Updated again
after a real RTAB-Map `.db` was recovered — it has NOT yet been
inspected or integrated; see §11 before touching it.**

## 0. Resume instructions (read first)

1. Confirm you are in `D:\SCANDALO`.
2. Confirm the branch and commit match §1 below (`git status`,
   `git log --oneline -3`).
3. Read `CLAUDE.md` and `docs/virgin1_handoff.md` through
   `docs/virgin7_handoff.md` plus this document — do not start Checkpoint
   4 work without them.
4. **Checkpoint 2 (Virgin 8 GPU preparation) is DONE** — see §4 for the
   full verification results and commit hash. **`.venv-ai` now has a
   real, verified, CUDA-enabled PyTorch install (`torch==2.16.0+cu132`)**;
   do not recreate it.
5. **Checkpoint 3 (Virgin 10 geometry-only Magic Ruler) is DONE** — see
   §5 for what was built, manually verified, and its commit hash.
6. **Checkpoint 4 (Virgin 11 dimensional-comparison foundation) is
   DONE** — see §6 and `docs/virgin11_handoff.md` for the full design,
   test coverage, and commit hash.
7. **A final four-checkpoint integration review was performed and is
   DONE** — see §6b. Two genuine defects were found, each reproduced,
   fixed, tested, and committed separately.
8. **A real RTAB-Map `.db` has been recovered** (NOT the Checkpoint 1-4
   feature branch itself — this is new project data, not code). It has
   been read-only inspected at a metadata level only; it has NOT been
   decoded, validated, or integrated into the backend in any way. See
   §11 for exactly what is known, what is still unverified, and the
   proposed next-session inspection/extraction plan. **Do not assume
   this database corresponds to any specific physical structure until
   its identity is verified.** No further milestone (Virgin 9, Virgin
   12, or otherwise) has been started; the project owner's instruction
   was to stop after recording this handoff and report for review.
9. Everything here is on the feature branch, not `main`, and not pushed.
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
   DONE; see §4.
3. **Virgin 10 geometry-only Magic Ruler** — frontend measurement-
   workflow improvements, backend-authoritative geometry preserved.
   DONE; see §5.
4. **Virgin 11 dimensional-comparison foundation** — deterministic
   design-vs-scan comparison module, strict unit/tolerance handling.
   DONE; see §6 and `docs/virgin11_handoff.md`.

(Virgin 9 is explicitly skipped per the project owner's instruction.)

## 4. Checkpoint 2 — Virgin 8 preparation (DONE, committed)

Scope, per the sprint instructions:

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

### 4.1 History of `.venv-ai` before this checkpoint completed (superseded by §4.2)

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
- **Net effect at that point: Checkpoint 2 had not actually started.**
  §4.2 below records what happened when it was resumed and completed.

### 4.2 Checkpoint 2 results (verified this session)

`pip install torch --index-url https://download.pytorch.org/whl/cu132`
was re-run to completion in `.venv-ai` (the earlier interrupted attempt
in §4.1 had left nothing installed, so this was a clean install, not a
resume). Live index check immediately before installing confirmed
`torch 2.16.0+cu132` is still the current wheel on that index (matching
`docs/virgin7_pytorch_proposal.md`'s earlier-session finding, now
reconfirmed rather than assumed stale).

**Verification output, `.venv-ai`, this machine:**

```
torch.__version__ : 2.16.0+cu132
torch.version.cuda: 13.2
torch.cuda.is_available(): True
torch.cuda.get_device_name(0): NVIDIA GeForce GTX 1660 SUPER
torch.cuda.get_arch_list(): ['sm_75', 'sm_80', 'sm_86', 'sm_90', 'sm_100', 'sm_120']
torch.cuda.get_device_capability(0): (7, 5)  -> sm_75 present in arch_list: True
```

- A real (not mocked) 2x2 CUDA matrix multiply was executed on-device
  (`torch.matmul` on two `device="cuda"` tensors), its result moved back
  to CPU with `.to("cpu")`, and checked against the hand-computed
  expected result — matched exactly.
- The identical operation was also run with `device="cpu"` from the
  start, confirming CPU fallback works independently of CUDA.
- `.venv` (Open3D/NumPy/Flask) reconfirmed unchanged after the install:
  `numpy==2.5.5`, `open3d==0.20.0`, `Flask==3.1.3`.
- `.venv-ai/` reconfirmed still matched by `.gitignore` (`git check-ignore
  -v` against a file inside `.venv-ai/Lib/site-packages/torch`) and
  `git status` stayed clean throughout — no part of `.venv-ai` is tracked.
- No compatibility blocker was found; nothing needed to be deferred to
  Checkpoint 3.

**New source added**, following the existing `backend/ai/` module
conventions (explicit status constants, dataclasses with `to_dict()`,
never raise for an expected/absent-dependency condition):

| File | Responsibility |
|---|---|
| `requirements-ai.txt` (new) | Documents the exact `.venv-ai`-only install command and the cu132 reasoning. Never installed into `.venv`; not referenced by any `.venv` tooling. |
| `backend/ai/inference_interface.py` (new) | Imports `torch` defensively (`try`/`except ImportError`, module-level `torch = None` on failure) — the one place in this codebase that imports it at all. `load_model()` returns an explicit `ModelLoadResult.status` of `model_unavailable` (torch not importable here), `weights_missing` (no file at the given path, or no real loader implemented yet — this project has no trained model), `invalid_backend` (loader returned an object with no callable `.run()`), or `loaded`. `run_inference()` propagates a non-`loaded` status verbatim (empty detections, same detail) instead of raising or returning an ambiguous empty list. `MockInferenceBackend` is test-only, always returns `status="synthetic"`, and every `Detection` it produces carries `is_synthetic=True` plus a detail string stating outright that it is not a real inference result. No model architecture, no pretrained weights, and no real detector are implemented — Checkpoint 2 is status-reporting plumbing only, exactly as scoped. |
| `backend/tests/test_inference_interface.py` (new, 19 tests) | Covers all four load statuses, propagation through `run_inference()` for each non-`loaded` status, the mock backend's synthetic labeling, and `to_dict()` round-trips. Deliberately monkeypatches the module's own `torch` reference (via `setUp`/`tearDown`) rather than relying on the real interpreter's torch presence, so the suite's result is identical whether it runs under `.venv` (torch genuinely absent — confirmed live: `torch_is_available() == False`, `ImportError: No module named 'torch'`) or `.venv-ai` (torch genuinely present — confirmed live: `torch_is_available() == True`, `cuda_is_available() == True` against the real GPU). Both were checked directly, not just inferred from the monkeypatched tests. |

**Test results:**

- Full Python suite (`.venv`, `python -m unittest discover -s backend/tests -t backend -p "test_*.py"`):
  **709 passed, 25 skipped, 0 failed** (690 baseline + 19 new
  `test_inference_interface.py` tests; the 25 skips are the same
  pre-existing real-scan-data skips as every prior checkpoint — unrelated
  to this change).
- Frontend (`website/`, unaffected by this backend-only change, re-run
  to confirm no regression): `42/42` Vitest tests passed; `npm run build`
  succeeded (same pre-existing >500KB chunk-size advisory as before).

**Known limitations, stated explicitly:**

1. No real detector, model architecture, or pretrained weights exist —
   `load_model()` can only reach `status="loaded"` in production once a
   future checkpoint supplies a real `loader`; until then, any real
   weights path a caller provides will report `weights_missing` with a
   detail explaining that no loader is implemented yet, not a false
   "ready" status.
2. `cuda_is_available()`/GPU-accelerated anything is only exercised
   where `.venv-ai` is the active interpreter. The project's Flask
   backend and all existing CLIs run under `.venv` and have no torch
   import anywhere — this checkpoint does not wire torch into any
   existing request path, CLI, or server route; that integration is not
   part of Checkpoint 2's authorized scope.
3. `MockInferenceBackend` must never be imported outside
   `backend/tests/` — nothing in this checkpoint enforces that at import
   time (no `backend/tests`-only guard), so it is a convention documented
   in the module docstring, not a hard constraint.

## 5. Checkpoint 3 — Virgin 10 geometry-only Magic Ruler (DONE, committed)

Frontend-only measurement-workflow improvements. Scope, as approved:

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

### 5.1 What was inspected first

Read `docs/virgin4_handoff.md` through `docs/virgin6_handoff.md` and the
entire `website/src/` + `website/tests/` tree before changing anything.
Key findings that shaped every decision below:

- **No backend route exposes manual plane-snapping.**
  `backend/web/measurement_routes.py`'s own docstring states this as a
  deliberate scope boundary: the picker only ever produces an
  `OBSERVED_POINT` (a raw cloud index), and `measurements/plane_snapping.py`
  (real, tested, used by `cli_measure.py --snap-*`) is never called from
  the web API. So a UI "snap toggle" for manual picks would control
  nothing real — per the approved requirement ("do not invent planes or
  pretend snapping succeeded"), no such control was added. Instead, the
  real `provenance` field the backend already returns per endpoint
  (`"observed_point"` today, always) is now surfaced honestly, with an
  explicit note that snapping is not wired into this endpoint — see
  `formatProvenanceLines` below.
- The Virgin 6 automatic dimension-candidate overlay (plane-pair
  evidence, provenance, graceful "no report available" handling) was
  already fully implemented and is the real plane-related functionality
  the backend supports end-to-end through the web API — left unchanged,
  verified still working.
- `selectionState.js`/`pickDecision.js`/`picking.js` already separated
  pure, unit-tested logic from Three.js/DOM glue (which the project's own
  convention leaves to manual browser verification, e.g. `picking.js`'s
  own comment on `resolvePickedIndex`); every new behavior below follows
  that same split.

### 5.2 What was built

| File | What changed / was added |
|---|---|
| `website/src/selectionState.js` | Added `selectionStage()` + three stage constants — a pure classification of the current pick state ("awaiting point A" / "awaiting point B" / "complete"), so the UI can state outright what a click does next. |
| `website/src/picking.js` | Added `shouldShowPreviewSegment(anchorIndex, hoverIndex)` — the pure decision behind the new hover "rubber band" preview (true only for two distinct real indices). |
| `website/src/measurementHistory.js` (new) | Pure state module for the measurement-history list: `makeHistoryEntry`, `pushEntry` (caps at `MAX_HISTORY_ENTRIES=50`, drops oldest), `undoLast`, `clearHistory`, `findEntryById`, `isMostRecent`. An entry is only ever constructed from fields the caller already has from a confirmed backend response — this module never computes or guesses one. |
| `website/src/labelFormat.js` | Added `formatProvenanceLines(report)` — shows each endpoint's real `provenance` from the backend response, plus an explicit "no plane snapping was applied (not available via the web API in this build)" note when both are `observed_point` (see §5.1). |
| `website/src/viewer.js` | Added a hover marker (cyan, semi-transparent sphere at the point currently under the cursor — cleared during a drag, via `event.buttons`) and a dashed, non-authoritative "rubber band" preview segment from point A to the hovered point while awaiting point B. Both are purely visual (`setPreviewAnchorIndex`, internal `_hoverIndex`); neither touches the real marker/segment/label code path, which still only ever reflects a backend-confirmed measurement or history entry. Hover raycasting is throttled to once per animation frame. |
| `website/src/main.js` | Wires the history panel (render, undo, clear, click-to-view-an-entry), the new stage/provenance text, and the hover-preview anchor. **A real pre-existing bug was found and fixed during manual verification**: once a measurement was complete, a click that hit empty space (a true no-op pick, per `selectionState.js`'s own documented contract) still re-ran `runMeasurement()` on the unchanged selection, because the handler checked only `isComplete()`, which stays true across a no-op. This silently re-measured the same two points and (once the history list existed to show it) surfaced as a confusing duplicate entry. Fixed by checking reference equality (`selection === previousSelection`) to detect a genuine no-op and skip entirely — this relies on `nextSelectionState`'s already-tested `toBe` contract, not a new assumption. |
| `website/index.html`, `website/src/style.css` | New `#bottom-panels` wrapper (selection-info + the new history panel, stacked) and a `@media (max-width: 820px)` / `(max-width: 480px)` responsive layout: the toolbar moves to a full-width band below the status bar and wraps, instead of staying at a fixed corner where its own (unpredictable) wrapped height would collide with the bottom panels. |
| `website/tests/*.test.js` | 21 new tests: `selectionStage` (3), `shouldShowPreviewSegment` (4), `measurementHistory.js` (11), `formatProvenanceLines` (2), `formatProvenanceLines`-adjacent import updates. `viewer.js`'s new hover/preview *rendering* code is Three.js/DOM glue and, per the project's existing convention (see `picking.js`'s own comment on `resolvePickedIndex`), is manually verified in-browser rather than unit tested — see §5.3. |

### 5.3 Manual browser verification (done this session)

No real scan data exists on this machine (§9). Per the approved
instructions, a small, clearly-synthetic point cloud (4000 random
points, `np.random.default_rng(42)`, two roughly-planar slabs) was
generated **only for this manual check**, loaded via the dev server +
Flask backend running locally, and then deleted — `scans/processed/` is
gitignored either way, so it was never at risk of being committed, and
it never stood in for real scan validation.

Verified, with screenshots, in the Browser pane:

- Hovering shows the new cyan hover marker at the actual nearest point
  (confirmed both "miss" and "hit" cases).
- Picking point A, then hovering a second point, shows the dashed cyan
  preview segment between them; it disappears when nothing is hovered.
- Completing a measurement shows the real backend-confirmed distance,
  provenance lines, and segment/label exactly as before, PLUS a new
  history entry.
- A second measurement adds a second entry (newest first in the list).
- Clicking an older history entry re-displays it on the viewer without a
  new backend call, and highlights it in the list.
- "Undo last" removes only the most recent entry, and only clears the
  on-screen display if that entry was the one being shown (verified both
  branches).
- "Clear" empties the history and resets the viewer to an empty
  selection.
- The empty-click duplicate-entry bug (§5.2) was reproduced, then
  re-verified fixed after the patch, by reloading and repeating the
  exact same click sequence.
- Responsive layout checked at 375×812 (mobile preset): toolbar moved
  below the status bar and wrapped; bottom panels and the evidence panel
  stacked without visually overlapping, both in the empty state and with
  a history entry present.
- Switching scans (re-verified via `loadScan`'s existing test coverage
  plus reading the code path) clears the history list, since point
  indices are not comparable across different clouds.

**Not re-verified live in-browser this session** (unrelated to this
change, and would need a generated report file to exercise): the Virgin
6 automatic dimension-candidate overlay's actual on-screen rendering.
`viewer.js`'s `showDimensionCandidates`/`clearDimensionCandidates`/
`setDimensionCandidatesVisible` methods were not modified by this
checkpoint (only new, separate hover/preview state was added alongside
them), and `dimensionOverlay.js`/`main.js`'s candidate-handling code
paths are unchanged, so no regression is expected there — but this is a
code-reading argument, not a fresh manual observation, stated here
rather than implied.

**Manual validation instructions for when a real scan is available**:
run `backend/cli_preprocess.py` to produce a real processed `.ply` under
`scans/processed/`, start `backend/server.py` and the `website/` dev
server (`npm run dev`), open the viewer, and repeat the checks in this
section against the real barracks geometry once it exists (see
`docs/virgin7_aspire_scan_restore.md` for recovering it).

### 5.4 Test results

- Frontend: **63/63** Vitest tests passed (42 baseline + 21 new);
  `npm run build` succeeded (same pre-existing >500KB chunk-size
  advisory, not an error).
- Full Python suite (unaffected — this checkpoint is frontend-only, rerun
  to confirm no regression): **709 passed, 25 skipped, 0 failed**.

### 5.5 Known limitations

1. Manual plane-snapping is still not exposed through the web API (§5.1)
   — this was a deliberate non-change, not an oversight. The honest
   provenance note is the extent of this checkpoint's "snapping" surface.
2. The hover marker/preview segment raycasts the whole point cloud once
   per animation frame while the mouse moves over the canvas; untested
   against a cloud far larger than this session's synthetic fixture or
   `barracks_cloud.ply` — flagged as a thing to profile once a large
   real scan is available, same spirit as `picking.js`'s own existing
   "may need per-scan tuning" flag for the pick threshold.
3. Measurement history is in-memory only (a page reload loses it) and is
   cleared on every scan switch by design (§5.2) — there is no
   persistence layer for it, and none was requested.

## 6. Checkpoint 4 — Virgin 11 dimensional-comparison foundation (DONE, committed)

Full detail in `docs/virgin11_handoff.md`. Summary: a new, separate
top-level package `backend/comparison/` (units.py, design_dimension.py,
scan_measurement_association.py, deviation_engine.py, intake.py,
comparison_report.py) plus `backend/cli_compare_dimensions.py`, with 104
new tests. The deviation engine (`compare()`) is the only place a
PASS/FAIL/INDETERMINATE outcome is ever decided, and every one of the
non-negotiable safeguards below is a named, tested branch in it, not
just a design intention — see `docs/virgin11_handoff.md` section 4 for
the exact order those checks run in. Full Python suite after this
checkpoint: 813 passed, 25 skipped, 0 failed (709 baseline + 104 new).
Frontend suite/build re-confirmed unaffected (63/63, build OK).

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

## 6b. Final four-checkpoint integration review (DONE, committed)

Performed after Checkpoint 4, before any push/merge, per the project
owner's explicit 12-point review instruction. Covered: the exact commit
list; the full branch diff against `main` (confirmed scoped to exactly
the four approved checkpoints); that the Virgin 10 ruler has no second
geometric measurement engine (every distance shown traces back to the
real backend `measureScan()` response); that Virgin 6 overlays and the
manual ruler remain independent; that Virgin 11's association schema
can be connected to the real Virgin 4 measurement-report schema without
inventing provenance; INDETERMINATE coverage for unknown scale/units/
association/tolerance/zero-value/boundary cases; cross-project/scan
isolation; `.gitignore` coverage; absence of hardcoded building/scan
assumptions; full regression; and the branch's exact relationship to
`main`/`origin/main` (6 commits ahead, never pushed).

Two genuine defects were found, each reproduced live before fixing and
reverified after, then fixed with focused tests and committed separately
(`fff1954`, on top of `ff225d4`):

1. `website/src/main.js`'s `clearAllHistory()` did not invalidate
   in-flight measurement requests the way `loadScan()` already did.
   Clicking "Clear" while a measurement was still awaiting the backend
   let that stale response later overwrite the just-cleared selection
   text and push a corrupted `A(null) <-> B(null)` entry back into the
   emptied history. Fixed with the same token-bump pattern already used
   elsewhere in the file.
2. `backend/comparison/deviation_engine.py`'s `ComparisonResult` only
   carried opaque `design_dimension_id`/`association_id` join keys, so
   an exported JSON/CSV report read on its own could not say which
   drawing or scan a result was about. Added `component_reference`,
   `source_drawing`, `scan_id`, `source_report_reference`, carried
   forward verbatim (never recomputed or guessed) at every return site.

Full Python suite after the fix: 820 passed, 25 skipped, 0 failed (813
baseline + 7 new). Frontend: 63/63 passed, build OK. No architectural
rewrite was introduced; no new milestone was started.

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
- `.venv-ai` (isolated, gitignored): now has a verified, working
  `torch==2.16.0+cu132` install with real CUDA detection against this
  GPU — see §4.2. Still contains nothing else (no Ultralytics, no
  pretrained weights).
- GPU: NVIDIA GeForce GTX 1660 SUPER, 6144 MiB VRAM, Turing architecture
  (compute capability sm_75) — `torch.cuda.get_device_capability(0)`
  confirms `(7, 5)` and `torch.cuda.get_arch_list()` includes `sm_75`.
- Driver: 610.47, reporting a maximum supported CUDA runtime of **13.3**
  (`nvidia-smi`'s "CUDA Version" field — a ceiling, not a wheel version
  to match exactly). `torch.version.cuda` reports `13.2`, confirming the
  installed wheel is at/under that ceiling as intended.
- Node.js: 26.15.1 LTS (installed via `winget install OpenJS.NodeJS.LTS`
  earlier this sprint), npm 11.21.3. `website/` frontend: Vite 8.4.4,
  Vitest 5.1.2, three.js 0.187.0.
- PyTorch: `torch 2.16.0+cu132`, installed and verified in `.venv-ai`
  only (§4.2); `.venv` has no torch import anywhere and is unaffected.

## 9. Known missing data (status changed — see §11)

- **Update:** a real RTAB-Map `.db` has since been recovered by the
  project owner (raw RGB/depth/calibration/pose/graph-link records
  present). It is **not** in this repository and has **not** yet been
  decoded, validated, or integrated — see §11 for the full status. The
  bullets below describe the state as of Checkpoints 1-4 and remain
  accurate for everything *other* than the recovered `.db` itself: no
  real scan data has been added to this repository, and nothing below
  has been superseded except the fact that a `.db` now exists somewhere
  on the project owner's machine.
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

*(Written before Checkpoint 2 started; step 5 below is historical.
Checkpoints 1-4 and the integration review are now all DONE — for the
actual next step, read §11, not step 5.)*

1. `cd D:\SCANDALO`
2. `git status` — expect clean, on `feature/scandalo-no-db-foundations`.
3. `git log --oneline -3` — expect this handoff's commit at HEAD (see
   the resume summary below for its exact hash once committed).
4. Read this file in full, plus `docs/virgin7_pytorch_proposal.md`.
5. ~~Proceed with Checkpoint 2 (§4)~~ — superseded; see §11 for the
   actual current next step (database inspection), not a new checkpoint.
6. Keep committing in small, scoped, tested steps on the same feature
   branch, exactly as Checkpoint 1 did.
7. Do not push or merge to `main` without the project owner's explicit
   review and approval, at every step.

## 11. RTAB-Map database recovered — pending inspection (next session)

**Status: a real RTAB-Map `.db` exists. It has had a read-only metadata
inspection only. Nothing has been decoded, validated, calibrated, or
integrated. No code in this repository reads it yet.**

### 11.1 What is confirmed so far (metadata-level only)

An initial read-only inspection of the recovered database reported:

- Valid SQLite database; integrity check OK.
- RTAB-Map database schema version `0.24.2`.
- 464 JPEG RGB frames.
- 464 PNG depth frames.
- 464 nonempty camera-calibration records.
- 464 nonempty pose records.
- 1,445 graph-link records.

This confirms the file is a structurally valid, non-empty RTAB-Map
database with the row counts a real scan session should have. **It does
not confirm anything about what was scanned, how accurate the poses
are, or what physical units or axes the coordinates use.**

### 11.2 Explicitly NOT yet done — do not assume otherwise

- **Not decoded or validated:** the raw RGB frames, depth frames,
  calibration records, and pose records have not been individually
  decoded, visually inspected, or cross-checked for consistency (e.g.
  whether poses are monotonic/plausible, whether depth and RGB frames
  are correctly paired, whether calibration intrinsics are sane).
- **Camera registration: unverified.** Whether RGB and depth frames are
  correctly spatially registered to each other has not been checked.
- **Depth scale: unverified.** The depth encoding's real-world scale
  factor (e.g. millimetres vs. another unit, and whether it is
  consistent across all 464 frames) has not been confirmed.
- **Coordinate-system interpretation: unverified.** Axis convention,
  handedness, and whether the pose graph's origin/orientation means
  anything physically meaningful has not been established.
- **Scan identity: NOT VERIFIED.** Per the project owner's explicit
  instruction, **do not assume this database corresponds to any
  specific named physical structure** (including any specific barracks
  building) until that identity is independently confirmed. Nothing
  about the `.db`'s internal content — filenames, timestamps, or
  metadata — should be treated as confirming which real-world structure
  was scanned.
- No backend code has been pointed at this file. No frames have been
  extracted. No AI model has touched it. Virgin 9 (structural
  recognition / YOLO training) has **not** been started.

### 11.3 Where the original file lives

The original database is on the project owner's machine, referred to in
this handoff only as "the recovered `.db`" (its exact local filename
and path are the project owner's own, not repeated here). It is
intended to be moved onto the GTX desktop (this project's primary
development machine) before any local analysis happens here — **that
transfer is the project owner's own action, not something this session
performed**. Per CLAUDE.md §8 ("never modify original scan data") and
this instruction's own item 7:

- The original `.db` file must be preserved byte-for-byte unchanged.
- It must stay **outside this Git repository** — never copied into
  `D:\SCANDALO`, never added or committed, regardless of where it
  physically sits on disk. All analysis must work from a **copy**, and
  even the copy should never be committed (it falls under the
  `scans/original/*` / `scans/processed/*` `.gitignore` rules already
  in place — see §9 — which already exclude any such file by pattern).
- No frame extracted from it (RGB images in particular — these may
  contain real, personal photographic content of a physical space) may
  ever be uploaded to an external service. Any inspection/extraction
  work must run entirely locally, using only the already-installed,
  offline-capable toolchain (`sqlite3`/Python's `sqlite3` module,
  Pillow/Open3D for decoding — no network calls).

### 11.4 Proposed read-only inspection & safe frame-extraction plan (for the next session — not yet executed)

This is a **proposal only**, to be reviewed and approved before any of
it runs. It deliberately stays read-only and local at every step:

1. **Work only from a copy.** Before anything else, copy the recovered
   `.db` to a location *outside* `D:\SCANDALO` (e.g. a scratch/working
   folder on the GTX desktop, never inside the repo), and treat that
   copy — never the original — as the thing every later step touches.
   Open every connection to it in SQLite read-only mode
   (`sqlite3.connect(f"file:{path}?mode=ro", uri=True)`), so even a bug
   in a later step cannot write back into it.
2. **Schema-level inspection first, no row data yet.** List tables and
   their row counts (already done once, per §11.1) and compare against
   RTAB-Map's known `0.24.2` schema documentation, to confirm which
   tables hold RGB blobs, depth blobs, calibration, poses, and links,
   and to check for any `NULL`/malformed rows before decoding anything.
3. **Decode a small sample, not the whole database.** Extract a
   handful (e.g. 3-5) of RGB and depth frames plus their paired
   calibration/pose rows to local temporary files, decode them with
   Pillow/OpenCV equivalents already available, and manually inspect:
   do RGB and depth appear spatially aligned; is the depth map's value
   range consistent with a plausible depth-scale factor; are poses
   changing smoothly frame-to-frame (consistent with a walked scan
   path, not noise).
4. **Only after the sample looks sane, consider a fuller extraction** —
   still local, still from the copy, still never uploaded anywhere —
   producing an intermediate point cloud/frame set for Open3D to load,
   the same way existing Virgin 1-6 code already loads `.ply` point
   clouds.
5. **Write a findings report, not a conclusion.** Document exactly what
   was checked and what remains unverified (depth scale, coordinate
   convention, scan identity) — this review phase is about inspection,
   not about deciding this data is production-ready.
6. **Explicitly out of scope for this plan:** no YOLO/Virgin 9 training,
   no structural-component recognition, no automatic unit assumptions,
   no claim of calibrated measurement accuracy, no push/merge, and no
   upload of any extracted frame to any external service.

### 11.5 What this session actually did

- Recorded this discovery and its current, honest verification status
  in this handoff document.
- Did **not** open, copy, move, or otherwise touch the original `.db`
  file in any way.
- Did **not** start Virgin 9, Virgin 12, or any new checkpoint.
- Did **not** push or merge the feature branch.
- Confirmed the pending review-fix work (§6b) was already fully
  committed and the tree was already clean before this update — there
  was no separate "pending stabilization checkpoint" left outstanding
  to finish.
