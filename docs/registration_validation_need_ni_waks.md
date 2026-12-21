# Registration-Validation Report — Minimal RGB-to-3D Experiment, "NEED NI WAKS.db"

**Status: validation experiment only, this session.** Builds on
`docs/registration_readiness_need_ni_waks.md` (commit `9852ed7`). No
Virgin 9, no YOLO, no change to `backend/geometry` or
`backend/measurements`, no push/merge.

## 1. What was built, and where

A small, standalone prototype, isolated from the production geometry
and measurement code so there is no ambiguity about whether the
existing engine was touched:

- [`backend/experiments/pixel_to_3d_validation.py`](../backend/experiments/pixel_to_3d_validation.py)
  — pure functions only: depth-pixel back-projection, intrinsics
  resolution-scaling, quaternion/pose math, and a frame-ID-mismatch
  guard.
- [`backend/tests/test_pixel_to_3d_validation.py`](../backend/tests/test_pixel_to_3d_validation.py)
  — 26 synthetic unit tests (known pinhole values, invalid/zero/
  negative/NaN/infinite depth, non-finite inputs, a real (non-integer)
  resolution ratio taken from this scan's actual dimensions, identity/
  rotation/translation pose composition, and frame-ID mismatches).
  **All 26 pass.** The full backend suite was re-run afterward:
  **846 tests, 0 failed, 25 skipped** (820 pre-existing + 26 new —
  exactly the prior baseline plus this module's own tests, confirming
  no regression).
- A throwaway runner script that loads real extracted frames and
  compares against the official cloud (§3) was kept in the session
  scratchpad, not committed — it is a one-off experiment runner with
  hardcoded ids and local paths specific to this scan, not generic
  tested source code, and it reads real per-frame data that this
  project's rules keep out of version control.

Neither file was imported by, or imports from, `backend/geometry` or
`backend/measurements`. Nothing here is wired into any CLI, API route,
or existing test suite beyond its own new test file.

## 2. Conventions verified from RTAB-Map's own source before writing any projection code

Per the explicit instruction not to assume RGB/depth alignment through
simple scaling and not to substitute guessed calibration, the exact
RTAB-Map source (`corelib/src/util3d.cpp`, `corelib/include/rtabmap/
core/util3d.h`, `CameraModel.h` — BSD-licensed, Copyright Mathieu
Labbe/IntRoLab, read from the `master` branch, not pinned to the
0.24.2 tag, which is flagged as a caveat) was read and quoted:

- **Exact per-pixel back-projection formula**, `projectDepthTo3D`,
  quoted verbatim:
  ```cpp
  pt.x = (x - cx) * depth / fx;
  pt.y = (y - cy) * depth / fy;
  pt.z = depth;
  ```
  with `depth` in metres, pixel invalid/`<=0` -> NaN. This project's
  `project_depth_pixel_to_camera_frame()` is a line-for-line port of
  this, returning `None` instead of NaN so a caller cannot silently
  treat an invalid point as real data — the one deliberate deviation
  from the source, made for safety, not convenience.
- **Depth units**: confirmed from multiple quoted doc comments —
  `CV_16UC1` depth images are in millimetres, `CV_32FC1` in metres;
  `CameraModel::project()`'s own doc: "Depth value at (u, v) in
  meters." This project's 16-bit depth PNGs are therefore divided by
  1000.0 before use, exactly as implemented.
- **Resolution-mismatch intrinsics scaling**: RTAB-Map's own
  `cloudFromDepth`/`cloudFromDepthRGB` scale `fx, fy, cx, cy`
  per-axis by `depth_dimension / rgb_dimension`. The quoted snippet
  suggested this ratio might be computed via integer division in
  RTAB-Map's own C++ (unconfirmed — the exact line was in an unread
  part of the source file). This project's own RGB:depth ratio is
  **exactly 3.75 on both axes** (`720/192 = 960/256 = 3.75`) — not an
  integer — so `scale_intrinsics_to_depth_resolution()` deliberately
  uses the precise real-valued ratio rather than risk an integer
  truncation, and a dedicated test
  (`test_real_project_resolution_ratio_is_not_an_integer_fraction`)
  uses this scan's actual resolutions to pin that choice down.
- **Output frame**: `projectDepthTo3D`'s result is in the camera's
  **optical** frame (RTAB-Map's own `cloudFromDepth` doc: "in the
  camera's optical coordinate system"), not world/map frame.
- **The `local_transform` ambiguity was deliberately sidestepped,
  not resolved by guessing**: RTAB-Map's own source comments disagree
  on whether `local_transform` maps camera→base or base→optical (see
  the prior report). Rather than pick one, this experiment uses
  RTAB-Map's own `--poses_camera` export directly — which the tool's
  own `--help` text describes as exporting "the camera frame (e.g.,
  optical frame)" pose, **already in the world/map frame**. That
  means no separate `local_transform` application, and no pose-
  composition-order guess, was needed at all for this specific
  experiment. This is stated as a scope limitation: this experiment
  validates the *optical-frame-pose* path specifically, not whatever
  a from-scratch reimplementation using raw `local_transform` plus a
  base-frame pose would produce — that remains open if a future task
  needs the base-frame path instead.

## 3. The experiment: 4 frames, both `map_id` segments, 32 sampled pixels

Per the explicit requirement to use at least one frame from each
`map_id` segment: **3 frames from `map_id=0`** (ids `1`, `232`, `437`
— `437` is the *last* node before the map split) and **1 frame from
`map_id=1`** (id `450`), all from the already-verified "fully usable"
443-id set (§2 of the prior report — image, depth, calibration, and
optimized pose all present for all four). Node ids are asserted to
match across calibration, depth, and pose data for every frame via
`require_matching_frame_ids()` before any computation — a deliberate
guard against exactly the kind of accidental cross-frame mixing this
round's instructions warned about.

For each frame, 8 pixels on a coarse grid with valid (non-zero) depth
were back-projected to a world-frame 3D point (via the pipeline in
§2), then compared to the **official, already-exported**
`NEED NI WAKS_cloud.ply` (943,342 points, built by `rtabmap-export
--cloud --mesh --texture --opt 2`, independently re-confirmed
structurally valid in the prior report) using a nearest-neighbor
search (Open3D `KDTreeFlann`).

### Results

| Frame | `map_id` | Pixels sampled | Mean NN distance | Max NN distance |
|---|---|---|---|---|
| 1 | 0 | 8 | 0.20 cm | 0.49 cm |
| 232 | 0 | 8 | 0.23 cm | 0.42 cm |
| 437 (last before split) | 0 | 8 | 0.05 cm | 0.09 cm |
| 450 (first segment after split) | 1 | 8 | 0.08 cm | 0.10 cm |
| **Overall (32 pixels, 4 frames)** | both | 32 | **0.14 cm** | **0.49 cm** |

Every one of the 32 sampled points landed within half a centimetre of
a real point in the official cloud; the median was 0.08 cm. Depth
values at the sampled pixels ranged from 700 mm to 3970 mm — not a
narrow or cherry-picked range.

## 4. What this does and does not establish

**Establishes, with real numbers**:
- This project's independent re-implementation of RTAB-Map's own
  per-pixel formula, depth-unit conversion, and resolution-scaling
  (§2) reproduces RTAB-Map's own point-cloud assembly to within
  sub-centimetre distance, for real pixels, in real frames, from this
  specific database.
- This holds **equally well on both sides of the `map_id` boundary**
  (frame `437`, the last node of segment 0, and frame `450`, early in
  segment 1, both show sub-0.1 cm agreement) — concrete evidence that
  the optimized (`--opt 2`) poses behave consistently across that
  boundary for this kind of per-pixel computation, extending the
  pose-continuity finding from the prior report (§2.1 there) with an
  actual projected-geometry check, not just a pose-coordinate
  comparison.
- The frame-ID-matching guard, invalid-depth handling, and resolution
  scaling all behaved exactly as designed on real (not just synthetic)
  data — none of the 4 frames hit a mismatch or an unexpected invalid
  pixel among the sampled ones.

**Does NOT establish**:
- **Real-world physical accuracy.** The comparison is between two
  things *both derived from the same depth images, the same
  calibration, and the same optimized poses* — the official cloud and
  this experiment's projected points share the same inputs, just
  processed by two different pieces of code. Close agreement proves
  **internal consistency** (this project's math matches RTAB-Map's own
  math), not that either one is correct relative to the physical
  structure. The prior report's conclusion stands unchanged: that
  requires an independent, hand-measured control point, which does
  not exist in this database (`ground_truth_pose` is empty) and was
  not introduced here.
- **The base-frame / `local_transform` path.** This experiment only
  validates the optical-frame-pose route (§2); it says nothing about
  whether this project's understanding of `local_transform`'s exact
  direction would be correct if a future task needed the base-frame
  pose instead of the camera-optical one.
- **Pixel-level RGB-to-depth registration beyond what was already
  known.** The sampled pixels were in depth-image coordinates; this
  experiment did not separately test whether a specific RGB pixel's
  color is the geometrically correct color for its corresponding
  depth-derived 3D point (that functional claim, from the prior
  report, rests on the official cloud already having per-point color —
  unchanged, not re-tested here).
- **Generality beyond 4 frames / 32 pixels.** This was deliberately
  minimal, per the approval's own scope; it is evidence, not an
  exhaustive validation of all 443 usable frames.

## 5. Unresolved assumptions / blockers carried forward

- `local_transform`'s exact direction (camera→base vs base→optical) —
  still ambiguous in RTAB-Map's own source comments, still not needed
  for this specific experiment, still open for any future work that
  needs the base-frame path.
- Whether RTAB-Map's own C++ computes the RGB:depth resolution ratio
  with integer or floating-point division — not independently
  confirmed from source; this project used the precise real-valued
  ratio, which the sub-centimetre match (§3) is at least consistent
  with, but that match is also consistent with the official cloud
  simply having been built the same way regardless of this detail, so
  it isn't proof either way.
- Absolute physical scale — still unvalidated; still requires an
  external hand-measurement, as stated in both this report and the
  prior one.

## 6. GO / NO-GO recommendation for Virgin 9

**Conditional GO, scoped specifically to continuing geometric/
registration work on this file — not a GO for Virgin 9's AI/
classification components, which depend on separate, unaddressed
questions (model selection, training data, hardware budget) that this
experiment does not touch.**

Specifically:
- **GO** on: using this file's 443 fully-usable frames, their
  `--opt 2` optimized camera-optical poses, and their exported depth +
  calibration, as a geometrically self-consistent input for further
  prototyping (e.g. extending this experiment to more frames/pixels,
  or building the next step of a measurement-validation pipeline) —
  the sub-centimetre internal-consistency result (§3) is real evidence
  this path works mechanically, not just plausible in principle.
- **NO-GO** on: treating any distance or dimension computed this way
  as a validated physical measurement, until the hand-measured control
  point experiment proposed in the prior report (§6 there) is actually
  run. Nothing in this session changes that.
- **NO-GO** on: using the raw `local_transform` + base-frame pose path
  for anything, until its direction ambiguity is resolved (e.g. by
  reading `CameraModel.cpp`'s actual implementation rather than just
  header comments) — this experiment's success does not cover that
  path.
- **Scan identity** remains unconfirmed and continues to be treated as
  a separate, unresolved question, irrelevant to the geometric findings
  above.

## 7. Data safety and scope discipline

- The original database was not opened this session; only already-
  extracted assets (`scans/processed/need_ni_waks/images`, `poses_opt2`,
  `mesh`) were read, all read-only.
- No image, depth frame, or generated geometry was committed; only
  the two new source files under `backend/` (pure math + tests, no
  real scan data embedded) are tracked.
- No YOLO training, no Virgin 9 implementation, no change to any file
  under `backend/geometry` or `backend/measurements`, no push, no
  merge.
