# Virgin 9 Geometric-Integration Checkpoint — RGB/Depth-to-3D Observation Layer

**Status: geometric infrastructure only, this session.** This is
explicitly **not** full AI-to-3D structural-component recognition.
No trained model, no component classification, no YOLO training, no
automatic 2D-detection-to-dimension conversion. Builds on
`docs/registration_validation_need_ni_waks.md` (commit `ce4f3ab`).

**Terminology note**: `docs/scandalo_no_db_sprint_handoff.md` (§3,
§11) previously defined "Virgin 9" specifically as "structural
recognition / YOLO training" and recorded it as explicitly skipped.
This checkpoint's own approval explicitly reuses the "Virgin 9" label
for a different, narrower scope -- "Virgin 9 geometric infrastructure,
NOT full AI-to-3D component recognition" -- so this document follows
that instruction, while flagging the naming history here for
traceability. The structural-recognition/YOLO milestone remains
un-started.

## 1. Review and verification (performed before any implementation)

- Re-read `CLAUDE.md` and the Virgin 7 (`docs/virgin7_handoff.md`) and
  Virgin 11 (`docs/virgin11_handoff.md`) handoffs for architecture
  context (dataset tooling, the dimension-comparison module). No
  Virgin 8/9/10 handoff documents exist; `docs/scandalo_no_db_sprint_handoff.md`
  is where "Virgin 9" was previously defined and recorded as skipped
  (see the terminology note above).
- Re-read `docs/registration_validation_need_ni_waks.md` in full.
- **Git state verified directly, not assumed**: branch
  `feature/scandalo-no-db-foundations`, HEAD `ce4f3ab`, working tree
  clean -- confirmed via `git status`/`git log -1`/`git branch
  --show-current` before any file was touched.
- **Camera conventions and depth/image association re-checked**: the
  exact formulas, units, and resolution-scaling already verified from
  RTAB-Map's own source in the prior report were re-used unchanged
  (see `backend/experiments/pixel_to_3d_validation.py`'s own
  docstring) -- nothing new was assumed here.
- **Nearest-neighbor methodology audit** (this is where this
  checkpoint's own review work found something real -- see §3 below):
  the prior minimal experiment sampled only 8 pixels per frame on a
  coarse 40px grid. That sparse, somewhat arbitrary sampling pattern
  is itself a form of sampling bias -- it never happened to land on a
  problematic pixel. A denser, systematic grid (every 16px) run for
  this checkpoint's broader audit did land on problematic pixels (see
  §3), confirming the earlier result was correct as far as it went,
  but incomplete coverage, not a guarantee of general correctness.
  The comparison itself remains, as stated in the prior report,
  **internal-consistency evidence relative to RTAB-Map's own pipeline,
  not independent physical-accuracy validation** -- that limitation is
  unchanged and still applies to everything in this document.

## 2. What was built

A new, separate package -- `backend/observations/` -- reusing the
already-validated math in `backend/experiments/pixel_to_3d_validation.py`
rather than reimplementing it. No file under `backend/geometry/` or
`backend/measurements/` was read for editing or modified; the two
packages have no import relationship with `backend/observations/` in
either direction, matching the existing project convention already
used between `backend/measurements/` and `backend/ai/`.

### A. Frame data contract -- [`backend/observations/registered_frame.py`](../backend/observations/registered_frame.py)

`RegisteredFrame` (frozen dataclass) carries exactly the fields this
checkpoint's approval listed: project/scan identifiers (optional,
`scan_identity_confirmed` defaults `False` and is rejected if `True`
without a `scan_id`), `source_session_id`, `frame_id`/`timestamp`, RGB
dimensions, depth dimensions plus an explicit
`depth_correspondence_method` string and `depth_correspondence_verified`
flag, per-frame RGB-resolution intrinsics, the optimized camera-optical
world pose, an explicit `coordinate_frame`/`units` pair, and a
`calibration_status` enum (`VERIFIED_OFFICIAL_EXPORT` /
`PRESENT_UNVERIFIED` / `MISSING`). `build_registered_frame()` validates
every field eagerly (type, finiteness, positivity, pose shape) and
never infers one field from another. `build_registered_frame_from_mapping()`
is a second, dict-shaped entry point for a different "source structure"
of caller data, proven equivalent to the keyword constructor by test.
`require_consistent_scan()` guards against mixing frames from two
different scans/sessions.

### B/C. Pixel-to-3D API with explicit failure statuses -- [`backend/observations/pixel_observation.py`](../backend/observations/pixel_observation.py)

`observe_pixel(frame, pixel_u, pixel_v, depth_value_mm, *,
expected_frame_id=None, max_depth_mm=None)` reuses
`project_depth_pixel_to_camera_frame`, `scale_intrinsics_to_depth_resolution`,
and `transform_point` from the already-validated prototype unchanged.
It returns a `PixelObservation` carrying one of exactly these
statuses, checked in this order so a caller always learns the real
reason, never a generic failure:

| Status | Meaning |
|---|---|
| `UNMATCHED_FRAME` | `expected_frame_id` was given and does not match the frame |
| `UNSUPPORTED_CONVENTION` | the frame's `coordinate_frame` is not the one convention this module supports (camera-optical pose already in world/map frame) -- never silently projected anyway |
| `MISSING_CALIBRATION` | intrinsics/RGB size missing, non-positive focal length, or `calibration_status == MISSING` |
| `MISSING_POSE` | no `camera_world_pose` |
| `INVALID_PIXEL` | non-finite pixel coordinate, or outside the depth image's own bounds |
| `NO_DEPTH` | depth is missing/non-finite/`<=0`, **or** exceeds a caller-supplied `max_depth_mm` (see §3) |
| `VALID` | a real 3D point was computed; `point_xyz`, `coordinate_frame`, `units`, and a `provenance` dict (source session, scan id, pose source, depth-correspondence method/verification flag) are all populated |

A status other than `VALID` never carries a point -- there is no
fallback/best-guess coordinate anywhere in this module.

### D. Future 2D-AI-output reference -- [`backend/observations/detection_reference.py`](../backend/observations/detection_reference.py)

`Detection2DReference` carries frame id, class label, confidence, an
explicit `image_coordinate_system` description (never assumed), and
**exactly one** of a bounding box (`bbox_xyxy`) or a mask reference
(`mask_reference` -- a pointer to where real mask data would live, not
mask pixels themselves). `is_synthetic` defaults `True`, matching the
existing `backend/ai/inference_interface.py` convention that a
synthetic/placeholder result must be labeled as such by default, not
by the caller remembering to say so.

**Deliberately not implemented, per this checkpoint's own
instructions**: any function converting a `Detection2DReference` (or
its bounding-box center) into a 3D point or a physical dimension.
CLAUDE.md section 5 and this round's approval both say a detection's
box center must never be assumed to lie on the target component, and
a 2D detection must never be automatically turned into a measurement
-- deciding which pixel(s) inside a box or mask are trustworthy enough
to back-project is real future work, not something to guess at here.

## 3. Testing

- **91 new synthetic unit tests** across three new test files
  (`test_registered_frame.py`, `test_pixel_observation.py`,
  `test_detection_reference.py`), covering every item this
  checkpoint's approval listed: frame-ID mismatch, incorrect/non-
  positive intrinsics, RGB/depth resolution scaling (checked against
  this scan's real non-integer 3.75x ratio), invalid and missing
  depth (including the new `max_depth_mm` bound), non-finite pixel
  coordinates, unavailable poses, cross-scan identity mismatches,
  two different source structures (keyword vs. mapping constructors),
  and known hand-computed mathematical fixtures.
- **Full backend suite**: **906 tests, 0 failed, 25 skipped**
  (846 from the prior checkpoint + a net 60 new here across the three
  new files plus three added to the prior round's own test file for
  the new `max_depth_mm` parameter).
- **Frontend**: **63/63 Vitest tests pass**, `npm run build` succeeds
  (same pre-existing >500KB chunk-size advisory as before, not an
  error). The website itself was not changed.

### Broader real-data correspondence audit (the actual finding this checkpoint surfaced)

Per the explicit instruction to run a broader audit and "report errors
and coverage honestly," a denser, systematic sweep (every 16px, ~165
pixels/frame, versus the prior round's 8 cherry-picked pixels/frame)
was run across **12 frames**: four spread through `map_id=0`, the
exact boundary pair (`437`, the last node before the split, and
`438`, the first after it), three more through `map_id=1`, and two
frames adjacent to the database's own known missing-data ids (`66`
next to missing `67`, `79` next to missing `78`). A throwaway runner
script (not committed -- real per-frame data, hardcoded ids) built a
`RegisteredFrame` for each from the already-extracted calibration/
depth/pose assets and called `observe_pixel()` for every grid pixel,
comparing every `VALID` result against the official reconstructed
cloud by nearest-neighbor distance, exactly as the prior report did,
but with far more pixels and more deliberately chosen "difficult"
cases.

**Without any depth bound** (`max_depth_mm` not set): 1,980/1,980
pixels returned `VALID` (no frame/pose/calibration gaps were hit), but
**30 of them -- all in nodes `436`, `437`, and `438`, right at the
map-split boundary -- had depth readings of 11,900mm to 16,156mm**
(11.9-16.2 *meters*), far outside this scan's own previously-
established plausible range (~0.37-3.81m, from the earlier extraction
report). Those 30 pixels' nearest-neighbor distance to the official
cloud ranged up to **10.5 meters** -- the single worst case (node 437,
pixel (88,120), depth 16,078mm) landed at world coordinate
`(1.116, -11.857, -1.546)`, nowhere near the rest of the reconstructed
room.

**This is a depth-data/sensor-noise finding, not a math or pose
error**: the back-projection formula and the pose transform are doing
exactly what they are supposed to with the input given; an
implausible depth reading correctly produces a point far from
everything else, because the *input* was bad. All 30 outlier pixels
clustered specifically in the three frames immediately around the
map-split (the ~174-second tracking-loss gap already documented in
the prior registration-readiness report) -- a real, reportable
pattern (noisier depth near whatever caused the tracking loss), not
investigated further here.

**With the new `max_depth_mm=4000.0` bound** (a value chosen only to
match this scan's own previously-established plausible range, not a
universal constant): all 30 outlier pixels are correctly rejected as
`NO_DEPTH` instead of silently producing a wildly wrong point. The
remaining **1,950 valid pixels** show:

| | Value |
|---|---|
| Mean nearest-neighbor distance | 0.145 cm |
| Median | 0.076 cm |
| 95th percentile | 0.489 cm |
| Max | 0.799 cm |

This is consistent with, and now far more thoroughly confirms, the
prior minimal experiment's sub-centimetre result -- across 1,950
pixels instead of 32, including the exact map-boundary frames once
their few outlier pixels are excluded. A separate "easy" (1,749 px,
mean 0.133cm) vs. "difficult" (201 px -- near the sensor's observed
min/max depth range or a steep local depth gradient/likely edge
pixel, mean 0.252cm) breakdown shows difficult pixels are *somewhat*
less precise but still sub-centimetre on average, not a separate
failure mode.

**What this does and does not establish, restated plainly**: this is
still internal-consistency evidence against RTAB-Map's own pipeline
(same depth, same poses, same intrinsics feed both sides of the
comparison), not independently validated physical accuracy -- that
limitation from the prior report is unchanged. What is new here is
real evidence that (a) the observation layer's explicit status
reporting (`NO_DEPTH` via `max_depth_mm`) is exactly the right tool
for a real failure mode this scan actually has, and (b) that failure
mode is concentrated, not scattered -- a result sparse sampling could
easily have missed entirely, which is itself the main point of
running a broader audit.

## 4. Known limitations and external calibration requirements

Carried forward, unchanged, from the prior two reports, still true:

- **No independent physical-accuracy validation exists.** Everything
  above compares two things built from the same inputs. The hand-
  measured control-point experiment proposed in
  `docs/registration_readiness_need_ni_waks.md` §6 has still not been
  run.
- **`local_transform`'s exact direction remains unresolved** in
  RTAB-Map's own source comments; this package's
  `supports_camera_optical_world_convention()` check exists
  specifically so a frame using that unresolved path is refused
  (`UNSUPPORTED_CONVENTION`) rather than silently projected.
- **Scan identity remains unconfirmed.** `RegisteredFrame.scan_id` is
  `None` for this scan in every example and test here;
  `scan_identity_confirmed` defaults `False` and this checkpoint never
  sets it `True`.
- **New this round**: this scan's depth data itself contains outlier
  readings (§3) concentrated near its map-split boundary. No default
  plausible-depth-range constant is baked into this package --
  `max_depth_mm` is opt-in and caller-supplied, because a sensible
  bound is scan-specific and this package does not have the standing
  to declare one universally. A future caller (e.g. a measurement or
  recognition pipeline built on this layer) must decide and supply
  that bound deliberately.
- **No AI-assisted recognition exists.** `Detection2DReference` is a
  reference container only; no model, no weights, no detection logic.

## 5. Full regression results

- Python: `python -m unittest discover -s backend/tests -t backend -p
  "test_*.py"` → **906 tests, 0 failed, 25 skipped.**
- Frontend: `npm test -- --run` → **63 passed (63)**; `npm run build`
  → succeeds (pre-existing chunk-size advisory only).

## 6. Local commit hashes

- Prior checkpoint (accepted baseline): `ce4f3ab`.
- This checkpoint's commit: recorded after this document and the code
  it describes are committed together (see the commit this file ships
  with).

## 7. Engineering safeguards respected

- `backend/geometry/` and `backend/measurements/` (Virgin 1-6) were
  not read for editing and were not modified.
- The original database and all extracted images/depth/poses/mesh
  stay under the already git-ignored `scans/` tree; nothing new was
  committed from there. The broader audit's sanitized aggregate
  numbers (no imagery, no per-pixel private data) were written to
  `scans/processed/need_ni_waks/broad_correspondence_audit_summary.json`,
  which stays git-ignored like the rest of that tree -- the numbers
  that matter are reproduced in §3 above instead.
- No YOLO training, no AI-assisted recognition claimed, no survey-
  grade or physical-accuracy claim made or implied anywhere in this
  document.
- The website (`website/`) was not changed.
- Nothing was pushed or merged.
