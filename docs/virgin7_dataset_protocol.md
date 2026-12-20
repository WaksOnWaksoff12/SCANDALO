# SCANDALO — RTAB-Map Data-Acquisition and Dataset-Preparation Protocol

Virgin 7. Read alongside `CLAUDE.md` and `docs/virgin1_handoff.md`
through `docs/virgin6_handoff.md`. This document is the reproducible
procedure for (1) preserving raw RTAB-Map session data going forward,
and (2) turning preserved sessions into a validated dataset manifest
using the `backend/ai/` modules this milestone built. It is a
*procedure*, not a report of what has already been done — see
`docs/virgin7_handoff.md` for that.

## 0. Why this document exists

Every prior milestone (Virgin 1–6) worked from exactly one real export:
`JOHN RICK BARRACKS.obj` + `.mtl` + a single baked texture-atlas `.jpg`.
That export has **no** raw RGB camera frames, no camera intrinsics, no
per-frame poses, no depth maps, and no RTAB-Map `.db` database — the
mesh/texture export process discards all of that. A 2D object detector
needs the raw frames (ideally with poses/intrinsics, so a detection can
eventually be projected back onto the 3D scan). This protocol exists so
that gap is not repeated for future scans.

## 1. Before any new scan: check whether the original session is recoverable

**This step requires physical access to the iPhone (or wherever the
original RTAB-Map session might still exist) and has not been done as
part of this audit — it is the project owner's own action item.**

1. Open the RTAB-Map app on the iPhone used for the original
   "JOHN RICK BARRACKS" scan.
2. Check the app's database/project list for a session matching that
   scan (by name or by date). RTAB-Map keeps its working session as
   `rtabmap.tmp.db` / a named `.db` until it is explicitly deleted or
   overwritten by a new scan using the same working file.
3. If found: **export the `.db` file itself** (RTAB-Map's own
   "Export" / share action for the database, not just the mesh/point
   cloud export used previously) before doing anything else that might
   overwrite it — copy it off the device (e.g. via the Files app, AirDrop,
   or RTAB-Map's own cloud/file export) to a durable location *before*
   starting any new scan on the same device.
4. If not found (overwritten, deleted, or never retained): the original
   session's raw frames/poses/intrinsics are very likely unrecoverable.
   A rescan of the same physical structure would be a **new session**,
   not a recovery of the old one — treat it and label it as such (a new
   `session_id`), never as if it were the original data.

**Do not assume the database's contents are complete just because the
file exists.** Even a recovered `.db` may lack depth frames, poses, or
intrinsics depending on RTAB-Map's recording settings at the time. Step
3 of section 2 below describes how to actually check.

## 2. For every future scan: what to export, and how to record what you got

### 2.1 Capture settings (on-device, before scanning)

In RTAB-Map's settings, before starting a new scan:
- Keep RGB-D odometry enabled (default) so poses are computed and saved
  alongside each frame.
- Do not disable image/depth saving in the database (some low-storage
  presets drop raw frames to save space, keeping only the resulting
  map) — if such an option is visible, keep raw frame storage **on**.

### 2.2 Export, at the end of every scanning session

Export **both** of the following, every time, going forward (decision
1 of the Virgin 7 approval):

1. **The mesh/point-cloud export** (as before): OBJ+MTL+JPG and/or PLY,
   into `scans/original/` under a name that identifies the physical
   structure and the scan date.
2. **The raw RTAB-Map session database** (`.db`), via RTAB-Map's own
   database export/share action — this is a new step relative to
   Virgin 1–6's workflow. Keep it as its own file, do not rename it to
   look like the mesh export (keep the association explicit in the
   session's metadata instead — section 3).

### 2.3 Inspect, do not assume, what the `.db` actually contains

Before treating a session as usable for 2D detection work, actually
open the `.db` (RTAB-Map Desktop's database viewer, on a machine where
it's installed, is the straightforward way) and confirm, item by item:

- Does it contain RGB frames per node (not just the final mesh)?
- Does it contain depth frames per node?
- Does it contain camera intrinsics (per-camera calibration)?
- Does it contain per-node poses (the trajectory)?

Record the answer to each as a `backend.ai.session_tracking.SessionMetadata`
entry (`has_raw_db`, `has_rgb_frames`, `has_depth_maps`,
`has_camera_intrinsics`, `has_camera_poses` — each `True`, `False`, or
left `None` if genuinely not yet checked). **Never set a field to
`True` without having actually looked** — this is the direct, checkable
implementation of the project owner's "do not assume database contents
are complete until inspected" instruction.

```python
from ai.session_tracking import SessionMetadata, write_session_metadata

meta = SessionMetadata(
    session_id="barracks_2026_02",
    source_description="JOHN RICK BARRACKS, iPhone 17 Pro Max LiDAR, re-scan",
    acquisition_date="2026-02-10",
    has_raw_db=True,
    has_rgb_frames=True,
    has_depth_maps=True,
    has_camera_intrinsics=None,   # not yet checked
    has_camera_poses=None,        # not yet checked
    notes="rtabmap.db exported via Files app; mesh exported separately as OBJ/MTL/JPG.",
)
write_session_metadata(meta, "datasets/sessions/barracks_2026_02/session_meta.json")
```

### 2.4 Extract RGB frames from the `.db` for annotation

RTAB-Map's own tools (the `rtabmap-export` command-line utility, or the
RTAB-Map Desktop database viewer's own image-export feature) can pull
the raw RGB frames back out of a `.db` as individual image files. This
project does not yet wrap that extraction step — it is a new
dependency/tool decision (installing RTAB-Map Desktop or its export
utilities on a development machine) that needs the same approval any
other new tool would, per CLAUDE.md section 9. Until approved and done,
place extracted frames under `datasets/sessions/<session_id>/images/`
once you do have them, one file per frame, with the label files (once
annotated) under `datasets/sessions/<session_id>/labels/` using the
same basename.

## 3. Use actual camera images for training, never the texture atlas

Per decision 5: once a session has real extracted RGB frames under
`datasets/sessions/<session_id>/images/`, those — never the OBJ's
single baked texture-atlas JPG — are what gets annotated and used for
YOLO training. The texture atlas remains useful for the existing
Virgin 1–6 geometry/visualization pipeline; it is not a substitute
source for 2D detection data (see `docs/virgin7_handoff.md` for the
technical reason why).

## 4. Building and validating a dataset manifest

Once at least one session has images (and, once annotated, label
files) in place:

1. Write a `DatasetManifest` JSON by hand (or a small ad hoc script) —
   see `datasets/README.md`'s "Building a manifest" section for the
   exact shape.
2. Run the validator:
   ```powershell
   .venv\Scripts\python.exe backend\cli_validate_dataset.py datasets\manifests\<name>.json `
     --classes datasets\classes.example.txt `
     --report datasets\manifests\<name>_validation_report.json
   ```
3. Read the printed summary and the written report for: missing files,
   duplicate images, malformed/out-of-range annotations, and the
   session summary.
4. The same run also prints a leakage-safe split plan (whole sessions
   assigned to train/val/test, never individual images) — with a
   **very small number of sessions, expect `val`/`test` to come back
   empty, with an explicit warning**. This is correct, expected
   behavior, not a bug: a meaningful held-out evaluation needs several
   independently-scanned structures, which do not exist yet.

### 4.1 Structure identity and dataset readiness checklist

Session-level splitting alone cannot prevent leakage once more than one
session scans the *same physical structure* -- nothing stops two
correlated sessions of one building landing in different splits. Once
more than one session exists:

1. For each session, decide and record its `structure_id` in that
   session's `session_meta.json` (`ai.session_tracking.SessionMetadata`)
   -- an arbitrary, project-chosen string shared by every session of the
   same physical structure. Leave it unset (`None`) if genuinely
   undetermined; never guess one just to fill the field.
2. Pass every known `session_meta.json` to the validator, once per file:
   ```powershell
   .venv\Scripts\python.exe backend\cli_validate_dataset.py datasets\manifests\<name>.json `
     --classes datasets\classes.example.txt `
     --session-metadata datasets\sessions\<session_a>\session_meta.json `
     --session-metadata datasets\sessions\<session_b>\session_meta.json `
     --report datasets\manifests\<name>_validation_report.json
   ```
   Sessions sharing a `structure_id` are then kept together in the same
   split. Two files disagreeing about one session's `structure_id` fail
   the run outright (exit code 1) rather than silently picking one.
3. Add `--strict-structure-evaluation` once an evaluation claim actually
   depends on confirmed leakage-safety, to fail instead of warn when any
   session's structure identity is still unknown.
4. Every run (with or without `--session-metadata`) prints a **Dataset
   readiness** status -- `not_ready`, `ready_for_annotation`, or
   `ready_for_splitting` (`ai.dataset_readiness`) -- composed from the
   manifest/annotation validation, the split plan's own warnings, and
   (when `--session-metadata` was given) which sessions still have no
   metadata recorded at all. This is a structural checklist, not a
   quality or generalization claim: `ready_for_splitting` means the data
   is well-formed, never that a model trained on it will perform well.

## 5. What this protocol does not yet cover (explicitly out of scope)

- Automated frame extraction from a `.db` (section 2.4) — needs a tool
  decision and approval first.
- An annotation tool/workflow (CVAT, Label Studio, or similar) — needs
  its own approval (CLAUDE.md section 9); not chosen yet.
- Any training, evaluation, or model-weight step — explicitly not
  authorized in this milestone.
- Any claim that a dataset built this way generalizes beyond the
  specific structures actually scanned — see the standing notes every
  `ai.dataset_report` carries, and `dataset_split`'s explicit
  few-sessions warnings.
