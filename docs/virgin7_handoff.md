# SCANDALO — Virgin 7 Handoff (Dataset Foundation)

**Status: implementation complete and tested on this machine, committed
locally in 8 commits (7 code/docs + this handoff), NOT pushed to
`origin/main`.** Per the explicit instruction "Do not push Git commits
or start Virgin 8 without my review" — no push has been made, and no
Virgin 8 work has started. See section 6 for exact commit hashes and
working-tree status.

Read alongside `CLAUDE.md`, `docs/virgin1_handoff.md` through
`docs/virgin6_handoff.md`, and `docs/virgin7_dataset_protocol.md` (the
reproducible acquisition/preparation procedure this milestone wrote).

## 0. What this milestone did NOT implement

Stated explicitly, separate from what §1–§4 describe as built, because
dataset-foundation tooling can otherwise read as more than it is:

- **YOLO training — not implemented.** No training loop, no training
  script, no trained weights of any kind exist in this project.
- **YOLO inference — not implemented.** Nothing in this codebase runs
  a YOLO model (or any model) against an image.
- **GPU-accelerated PyTorch — not available.** PyTorch itself is not
  installed on this machine (§4); CUDA-accelerated training/inference
  has not been attempted, configured, or verified in any way.
- **Real annotated image datasets — do not exist.** Every automated
  test uses tiny synthetic fixtures (§1 item C). `datasets/sessions/`
  is empty except `.gitkeep`. No real RGB frame has been annotated.
- **AI-to-3D projection — not implemented.** Nothing in this project
  projects a 2D detection (real or hypothetical) back onto a point
  cloud, mesh, or plane. `ai.dataset_report`'s own standing notes say
  this explicitly on every report it writes (section 2's
  `ai/dataset_report.py` entry).

What this milestone **did** build is validation/tracking/splitting
*infrastructure* for a dataset that does not exist yet — see §1–§4.

## 1. Scope actually authorized and built

Per the project owner's "VIRGIN 7 DIRECTION APPROVAL" message, items
A–F were authorized; training, weight downloads, Ultralytics/PyTorch
installation, an annotation platform, and any Virgin 1–6 algorithm
change were explicitly **not**. This milestone implements exactly A–F:

| Item | What was built |
|---|---|
| A | `datasets/{sessions,manifests,splits}/` folder structure, `.gitkeep` placeholders, `.gitignore` rules mirroring `scans/`'s existing pattern. |
| B | `backend/ai/dataset_manifest.py`, `annotation_validation.py`, `session_tracking.py`, `dataset_split.py`, `dataset_report.py`, and `backend/cli_validate_dataset.py` tying them together. |
| C | Every test uses tiny synthetic fixtures (tempfile-based, a handful of fake images/labels) — never real imagery, and no test anywhere claims a model-accuracy result (there is no model). |
| D | Dedicated unittest coverage for missing files, invalid labels, duplicate images, session leakage, and deterministic splitting — see §3. |
| E | `docs/virgin7_dataset_protocol.md`. |
| F | §4 below (environment audit, carried over from the preceding desktop-audit turn and re-confirmed here). |

No code outside `backend/ai/`, the one new CLI, and the new test files
was touched. No Virgin 1–6 module was modified.

## 2. New modules and their responsibilities

All under `backend/ai/` (previously an empty placeholder) and
`backend/cli_validate_dataset.py`:

| Module | Responsibility |
|---|---|
| `ai/dataset_manifest.py` | `DatasetImage`/`DatasetManifest` (frozen dataclasses); `load_manifest`/`write_manifest` (JSON, same overwrite/directory-safety conventions as every prior report writer); `validate_manifest()` — checks every referenced image/label file exists, flags a duplicate `image_path` entry, and flags duplicate **image content** across different paths via SHA-256 hashing (same technique Virgin 6's `dimension_candidate_report.py` uses for artifact provenance). `is_inside_raw_sessions_dir()` mirrors `geometry.point_cloud_writer.is_inside_original_scans_dir` so generated output can never land inside `datasets/sessions/`. |
| `ai/annotation_validation.py` | `parse_yolo_label_file()`/`validate_label_file()`/`validate_annotations()`. Checks field count/numeric parsing, class-id range, degenerate (zero/negative width or height) boxes, out-of-[0,1]-bounds boxes (with a small float epsilon for an edge landing exactly at 0/1), and exact-duplicate box lines. A malformed line is reported per-file, never raised past the file it's in. Never opens the image file (no Pillow/OpenCV dependency). |
| `ai/session_tracking.py` | `summarize_sessions()` — deterministic, sorted per-session image/label counts. `SessionMetadata` — a tri-state (`True`/`False`/`None`="not yet inspected") record of whether a session's raw `.db`, RGB frames, depth maps, camera intrinsics, and camera poses are actually known to exist, per the project owner's explicit "do not assume" instruction. |
| `ai/dataset_split.py` | `plan_leakage_safe_split()` — assigns whole *sessions* (never individual images) to train/val/test via a seeded shuffle + largest-remainder ratio rounding; deterministic for a given session set/seed/ratios regardless of input order. With fewer than 2 sessions, everything goes to `train` with an explicit warning instead of silently faking a split. `apply_split_to_manifest()` partitions an actual manifest by a computed plan. |
| `ai/dataset_report.py` | Aggregates manifest validation + annotation validation + session summaries + split plan into one JSON report pre-populated with three standing notes: no fabricated labels, no 3D-correspondence claim, no model-accuracy claim — mirroring every prior milestone's self-describing report convention. |
| `backend/cli_validate_dataset.py` | CLI tying the above together: `python backend/cli_validate_dataset.py <manifest> --classes PATH [--dataset-root PATH] [--split-ratios T,V,T] [--split-seed N] [--report PATH [--overwrite-report]]`. Never imports torch/ultralytics; never trains; exit codes `0`/`1`/`2` following the project's established pattern. |

## 3. Automated test results

```powershell
.venv\Scripts\python.exe -m unittest discover -s backend/tests -t backend
```
**655 tests passed, 25 skipped, 0 failures** (552 Virgin 1–6 baseline +
103 new Virgin 7 tests), run on this machine with no real scan data
present (hence the skips — all pre-existing, all expected; see the
preceding desktop-audit report in this session for why 25 rather than
Virgin 6's documented 1).

New test files, one per module, covering exactly the five categories
the approval named:

| Requirement | Covered by |
|---|---|
| Missing files | `test_dataset_manifest.py` (`test_missing_image_file_is_reported`, `test_missing_label_file_is_reported`), `test_cli_validate_dataset.py` |
| Invalid labels | `test_annotation_validation.py` (parse errors, out-of-range class id, degenerate box, out-of-bounds box) |
| Duplicate images | `test_dataset_manifest.py` (`test_duplicate_image_path_entry_is_reported`, `test_duplicate_image_content_under_different_paths_is_reported`) |
| Session leakage | `test_dataset_split.py` (whole-session assignment, single-session warning, few-sessions generalization warning) |
| Deterministic splitting | `test_dataset_split.py` (`TestDeterminism`: same seed/input → same result; input order irrelevant) |

Plus `test_session_tracking.py` (tri-state metadata, session
summaries) and `test_dataset_report.py` (end-to-end assembled-report
JSON round-trip) for the remaining modules, and
`test_cli_validate_dataset.py` (13 subprocess-based tests covering the
happy path, report overwrite protection, and every problem-detection
case end-to-end through the CLI).

One deliberate deviation from Virgin 1–6's own test convention, worth
flagging explicitly: those five CLI test files hardcode
`PROJECT_ROOT / ".venv312" / "Scripts" / "python.exe"`, which fails on
this machine (its venv is named `.venv`) until a directory junction is
created (see the preceding audit turn, §2). The **new**
`test_cli_validate_dataset.py` uses `sys.executable` instead, so it
works on any machine without that workaround. This is a difference
only in the new file — no existing Virgin 1–6 test file was touched or
"fixed."

## 4. Environment status (item F)

Re-confirmed on this machine, same findings as the preceding audit
turn:
- **Node.js/npm: not installed.** Frontend tests/build remain
  unverifiable here; irrelevant to this milestone's scope (nothing in
  `website/` was touched).
- **PyTorch: not installed.** `import torch` raises `ModuleNotFoundError`.
  Not installed as part of this milestone — none of the new code
  imports it.
- **Ultralytics: not installed.**
- GPU: NVIDIA GeForce GTX 1660 (SUPER), driver reports CUDA 13.3,
  6144 MiB total VRAM — unchanged from the audit, untested against
  PyTorch since PyTorch isn't installed.
- **This GTX desktop has no real scan data at all.** `scans/original/`
  and `scans/processed/` contain only `.gitkeep` — no
  "JOHN RICK BARRACKS" OBJ/MTL/JPG, no Virgin 2–6 generated PLY/JSON
  outputs. **No RTAB-Map raw data (`.db`, RGB frames, depth maps,
  camera intrinsics, camera poses) has ever existed on this machine or
  anywhere in this repository, for any scan.** Every real-scan-dependent
  automated test self-skips as a result (§3's 25 skips). This is the
  same finding the preceding audit turn already reported; it is
  restated here because it is exactly the condition that makes §0's
  "no real annotated image datasets" true, not a coincidence.

## 5. Known limitations

1. **No real dataset exists yet.** Every test uses tiny synthetic
   fixtures; `datasets/sessions/`, `datasets/manifests/`, and
   `datasets/splits/` are empty except `.gitkeep`. This milestone is
   infrastructure only, exactly as scoped.
2. **The original "JOHN RICK BARRACKS" RTAB-Map session's
   recoverability has not been investigated** — that requires physical
   access to the iPhone (or wherever the session might still exist),
   which is the project owner's own action item per
   `docs/virgin7_dataset_protocol.md` section 1, not something
   performed in this session.
3. **No automated manifest-generation tool exists yet** — a manifest is
   currently written by hand or an ad hoc script, matching what
   `datasets/README.md` documents. Building one was not authorized and
   would need a design decision about how raw session folders map to
   manifest entries, which depends on real data's actual shape.
4. **No RTAB-Map `.db` frame-extraction tooling exists in this
   project.** Extracting RGB frames from a `.db` needs RTAB-Map's own
   desktop tools, a new-tool decision not made in this milestone (see
   protocol doc section 2.4).
5. **The 2D overlap/duplicate-box/annotation checks are syntactic and
   geometric only** — nothing here understands image content. A label
   file can be syntactically perfect and still describe the wrong
   object; this module cannot and does not check that.
6. **`plan_leakage_safe_split()`'s ratio application is by session
   count, not image count** — with very uneven session sizes (one
   session with 5 images, another with 5,000), a ratio like `0.7/0.15/0.15`
   applied to session *counts* will not produce that same ratio of
   *images* per split. This is a deliberate simplicity choice for the
   current near-zero-session reality, flagged here as a thing to
   revisit once real multi-session data exists.
7. **Session-level splitting alone does not prevent leakage if multiple
   sessions capture the same physical structure.** `plan_leakage_safe_split()`
   treats every distinct `session_id` as independent and safe to place
   in different splits. That is only true if each session really is a
   *different* physical structure (or a genuinely disjoint portion of
   one). Two sessions that are, say, two separate scanning passes of
   the *same* barracks building would still be highly correlated with
   each other — same walls, same doors, same lighting, same
   construction quirks — even though they are different `session_id`
   values and would currently be allowed to land in different splits.
   **This module has no concept of "physical structure" above the
   session level and cannot detect this case.** Before evaluation ever
   claims to measure generalization, a structure-level (or
   building-level) grouping key, coarser than individual session,
   should be considered: sessions of the same physical structure
   grouped together and assigned to the same split as a unit, the same
   way this module already assigns images within one session as a
   unit. Not implemented in this milestone — flagged here as a design
   gap for before any real evaluation claim is made, not an oversight
   silently left in place.
8. All Virgin 1–6 limitations remain unchanged and unrelated to this
   milestone's code (it imports nothing from `backend/geometry` or
   `backend/measurements`, and touches no file either package owns).

## 6. Git status

**7 commits made locally on `main`, on top of `4cd59e1` (Virgin 6's
last, already-pushed commit). Nothing pushed.** This document's own
commit (see the project owner's checkpoint-approval message) will be
the 8th. Commits, oldest first:

```
5651b9b Virgin 7 Stage A: dataset folder structure and gitignore rules
bade7ef Virgin 7 Stage B: dataset manifest model and structural validation
889b196 Virgin 7 Stage B: YOLO annotation validation
024b2d3 Virgin 7 Stage B: session grouping and tri-state source metadata
36d364c Virgin 7 Stage B: leakage-safe, deterministic session-level splitting
b8e9e0b Virgin 7 Stage B: aggregated dataset report and validation CLI
affa682 docs: Add Virgin 7 RTAB-Map acquisition and dataset protocol
```

`git status` immediately before this document's own commit: working
tree clean except this file itself, untracked. `origin/main` is still
exactly `4cd59e1` (verified via `git fetch` + `git rev-parse`
immediately before writing this section) — local `main` is **7 commits
ahead of `origin/main`**, about to become 8.

A local, git-ignored directory junction `.venv312` → `.venv` also
exists on this machine (created during the preceding audit turn so the
pre-existing hardcoded-path CLI tests could run here); it is not a
tracked change and does not affect any other machine.

## 7. Proposed next milestone (not started — for discussion only)

Not proposed here by design, matching the project's own precedent
(Virgin 5's handoff section 13) of stopping at the engineering report
when a milestone's own instructions say to await review. The real
blocking dependency remains unchanged from the audit: whether the
original RTAB-Map session is recoverable (protocol doc section 1), and
when/whether new structures will be scanned with the full acquisition
protocol in section 2.
