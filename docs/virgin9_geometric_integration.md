# Virgin 9 Geometric-Integration Checkpoint — RGB/Depth-to-3D Observation Layer

**This document was corrected by a subsequent final-quality-review
pass (commit after `8c771a3`). Two things in the original version of
this document were wrong and are fixed below, not just appended:**

1. **§3 claimed "91 new synthetic unit tests."** The real number,
   reconciled by direct test-method counting (not re-estimated from
   memory), is **60** (25 + 22 + 13 across the three new test files,
   0 new in the one modified file) -- matching `846 + 60 = 906` exactly.
   "91" does not correspond to any real count this checkpoint produced;
   it was a plain arithmetic error in the original write-up and commit
   message. See the corrected §3 for the full reconciliation.
2. **§3 characterized the 30 depth-boundary anomalies as
   "sensor noise"/"an outlier" without having actually looked at what
   they were.** A targeted investigation (RGB crops, raw depth
   scanlines) run for this review found a concrete, non-noise cause:
   an **open doorway to the outdoors**, visible in all three affected
   frames. See the corrected §3 for the evidence.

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

### 3.1 Test-count reconciliation (corrected)

Counted directly with `grep -c "    def test_"` per file, and cross-
checked against `unittest discover`'s own reported totals at each
commit -- not re-derived from memory a second time:

| File | New test methods |
|---|---|
| `test_registered_frame.py` (new file) | 25 |
| `test_pixel_observation.py` (new file, this checkpoint's original commit) | 22 |
| `test_detection_reference.py` (new file) | 13 |
| `test_pixel_to_3d_validation.py` (modified: import-path fix only) | 0 |
| **Total new, commit `8c771a3`** | **60** |

`git diff --name-status ce4f3ab 8c771a3 -- backend/tests/` confirms
only additions and one modification (`A`/`A`/`M`/`A`) -- **no test
file was deleted or renamed**, and `grep` for `@unittest.skip`/`@skip`
across the three new files and the one modified file returns zero
matches -- **no test was newly skipped**. The 25 skipped tests are
unchanged, pre-existing ones (stable across the 820→846→906→910
progression this session).

- Baseline before this checkpoint (commit `ce4f3ab`): **846 tests**,
  0 failed, 25 skipped.
- This checkpoint's original commit (`8c771a3`): **846 + 60 = 906**
  tests, confirmed by a fresh `unittest discover` run: **906 tests,
  0 failed, 25 skipped.**
- This final-review pass added 4 more tests (strengthening the
  `max_depth_mm`-disabled-by-default test to also check the computed
  point, one new explicit "valid distance far above 4000mm" test, and
  two new multi-scan-reusability tests -- see §3.3): **906 + 4 = 910**,
  confirmed by a fresh run: **910 tests, 0 failed, 25 skipped.**

**The original document's "91 new synthetic unit tests" claim was
wrong.** The correct figure for commit `8c771a3` is 60. No tests were
excluded, renamed, or replaced in producing either number -- both are
pure additions on top of the 846-test baseline.

### 3.2 Depth-boundary anomalies: investigated, not assumed (corrected)

Per the explicit instruction to run a broader audit and "report
errors and coverage honestly," a denser, systematic sweep (every
16px, ~165 pixels/frame, versus the prior round's 8 cherry-picked
pixels/frame) was run across **12 frames**: four spread through
`map_id=0`, the exact boundary pair (`437`, the last node before the
split, and `438`, the first after it), three more through `map_id=1`,
and two frames adjacent to the database's own known missing-data ids
(`66` next to missing `67`, `79` next to missing `78`). A throwaway
runner script (not committed -- real per-frame data, hardcoded ids)
built a `RegisteredFrame` for each from the already-extracted
calibration/depth/pose assets and called `observe_pixel()` for every
grid pixel, comparing every `VALID` result against the official
reconstructed cloud by nearest-neighbor distance.

**Without any depth bound** (`max_depth_mm` not set): 1,980/1,980
pixels returned `VALID`, but **30 of them -- all in nodes `436`,
`437`, and `438`, right at the map-split boundary -- had depth
readings of 11,900mm to 16,156mm** (11.9-16.2 *meters*), far outside
this scan's own previously-established plausible range
(~0.37-3.81m). Those 30 pixels' nearest-neighbor distance to the
official cloud ranged up to **10.5 meters**.

**This checkpoint's own original report called this "a depth-data/
sensor-noise finding" without having actually looked at the evidence.
This final review did look, per the explicit instruction not to
assume noise, and found a concrete, different, non-noise cause:**

1. **The extreme-depth pixels in all three frames form a contiguous
   region, not scattered speckle.** For node 437, every depth pixel in
   the frame is non-zero (no missing-data mask at all), and 2,967 of
   its 49,152 pixels (6.0%) exceed 4,000mm -- a solid block at depth-
   image coordinates u:27-110, v:62-172, not isolated single-pixel
   spikes.
2. **The corresponding RGB region (scaled by the exact 3.75x RGB:depth
   ratio) was cropped and visually inspected.** In all three frames
   (`436`, `437`, `438`), that region shows **an open door with
   daylight/dusk visible through the gap: dirt ground, a tent-like
   structure, and open sky outdoors** -- not a reflective surface, a
   sensor-confusion pattern, or anything resembling noise.
3. **A raw horizontal scanline through node 437's depth image (row
   v=100, u=90-130) confirms this is a real, smoothly-varying signal,
   not noise**: readings drop steadily and continuously from 15164mm
   through 15148, 15117, ... down to 14757mm as u increases across the
   open doorway -- a real, slowly-changing distant surface, not random
   jitter -- then transition sharply at u=109→110 (15148mm → 2550mm,
   one pixel) to the much nearer door/frame surface. A real depth
   camera produces exactly this shape at a genuine object-edge
   silhouette; uncorrelated sensor noise would not.
4. **Why the nearest-neighbor distance is enormous even though the
   depth reading is real**: the official reconstructed cloud
   (`NEED NI WAKS_cloud.ply`) is an interior-focused reconstruction.
   Whatever is visible through this open doorway (the exterior ground,
   the distant tent) was correctly measured by the depth sensor for
   these few frames, but there is no corresponding point in the
   official cloud for it to match against -- not because the
   projection math is wrong, but because the official reconstruction
   does not include that exterior area (whether from its own export
   range defaults or simply insufficient multi-view support for a
   region seen from only one or two frames in passing). A 10-meter
   "error" against a cloud that was never going to contain that point
   is not evidence of a registration failure.
5. **This also offers a plausible (not confirmed) explanation for why
   the map_id split exists where it does**: the operator appears to
   have walked past/through an open exterior doorway right around the
   timestamp of the ~174-second tracking-loss gap already documented
   in the prior registration-readiness report. A sudden indoor/outdoor
   lighting and depth-range change is a classic SLAM tracking-loss
   trigger. This is offered as a plausible reading of the same already-
   documented timestamps, not as a new, independently verified fact.

**Corrected characterization**: these 30 pixels are genuine depth
readings of real exterior geometry, visible through an open doorway,
that the interior-focused official reconstruction does not cover --
not sensor noise, and not a defect in this checkpoint's math, pose
handling, or calibration.

### 3.3 Depth-plausibility filter: verified, not just claimed

- **`max_depth_mm` defaults to `None` and is disabled by default**:
  confirmed by reading the implementation directly --
  `backend/observations/pixel_observation.py`'s check is
  `if max_depth_mm is not None and depth_value_mm > max_depth_mm`, so
  omitting the argument applies no filtering at all, for any depth
  value including the real 16,078mm case from §3.2.
- **Rejected observations return an explicit, inspectable status**:
  `ObservationStatus.NO_DEPTH`, with a `.detail` string that
  distinguishes "missing/non-finite/zero/negative" from "exceeds
  caller-supplied max_depth_mm=<value>" -- never a silent drop and
  never conflated with a different failure mode's detail text.
- **4,000mm is documented, explicitly, as a trial value, not a
  universal maximum valid depth**: both `pixel_observation.py`'s own
  docstring and §4 below state it was "chosen only to match this
  scan's own previously-established plausible range, not a universal
  constant," and that a sensible bound is scan-specific and left to
  the caller.
- **New tests added this review, specifically for "valid distances
  greater than 4000mm when no threshold is configured"**:
  `test_no_max_depth_means_no_filtering` now asserts not just the
  `VALID` status but the actual computed point (`z == 16.0m` for a
  16,000mm input), and a new `test_valid_distance_far_above_4000mm_without_threshold`
  reproduces the real audit's own worst case (16,078mm) and asserts it
  remains `VALID` with the correct computed depth when no bound is set.
- **The filter does not manufacture accuracy**: §3.4's filtered
  statistics are reported alongside the unfiltered ones, explicitly
  labeled as "pixels where a real reading was excluded by a caller's
  own choice of bound," not as evidence that the underlying geometry
  is more accurate than it was before filtering -- see §3.4's framing.

### 3.4 Registration metrics: before and after, with frame-level breakdown

**Raw (no `max_depth_mm`), per frame:**

| Node | `map_id` | Valid pixels | Rejected | Mean NN dist | Max NN dist |
|---|---|---|---|---|---|
| 2 | 0 | 165 | 0 | 0.10 cm | 0.68 cm |
| 100 | 0 | 165 | 0 | 0.10 cm | 0.61 cm |
| 250 | 0 | 165 | 0 | 0.32 cm | 0.70 cm |
| 400 | 0 | 165 | 0 | 0.08 cm | 0.56 cm |
| 436 | 0 | 165 | 0 | 0.27 cm | 7.43 cm |
| **437 (boundary)** | 0 | 165 | 0 | **58.11 cm** | **1052.76 cm** |
| **438 (boundary)** | 1 | 165 | 0 | 0.28 cm | 14.91 cm |
| 445 | 1 | 165 | 0 | 0.08 cm | 0.50 cm |
| 455 | 1 | 165 | 0 | 0.12 cm | 0.53 cm |
| 463 | 1 | 165 | 0 | 0.08 cm | 0.57 cm |
| 66 | 0 | 165 | 0 | 0.31 cm | 0.74 cm |
| 79 | 0 | 165 | 0 | 0.31 cm | 0.80 cm |
| **Overall (1,980 px)** | -- | 1,980 | 0 | **5.014 cm** | **1052.763 cm** |

**Filtered (`max_depth_mm=4000`), per frame:**

| Node | Valid pixels | Rejected (`NO_DEPTH`) | Mean NN dist | Max NN dist |
|---|---|---|---|---|
| 2, 100, 250, 400, 445, 455, 463, 66, 79 | 165 each | 0 each | unchanged from the raw table | unchanged from the raw table |
| 436 | 155 | 10 | 0.06 cm | 0.53 cm |
| **437 (boundary)** | 148 | 17 | 0.07 cm | 0.50 cm |
| **438 (boundary)** | 162 | 3 | 0.09 cm | 0.61 cm |
| **Overall (1,950 valid / 30 rejected)** | 1,950 | 30 | **0.145 cm** | **0.799 cm** |

**Residual statistics, overall, filtered:** mean 0.145cm, median
0.076cm, 95th percentile 0.489cm, max 0.799cm. **Easy** pixels (1,749,
away from the sensor's observed depth extremes or a steep local
gradient): mean 0.133cm, max 0.700cm. **Difficult** pixels (201, near
those extremes/gradients): mean 0.252cm, max 0.799cm -- noticeably
less precise but still sub-centimetre on average, not a separate
failure mode.

**What this does and does not establish -- restated with the
corrected cause in mind**: nearest-neighbor distance to the official
cloud measures **agreement between this checkpoint's own
re-implementation and RTAB-Map's own point-cloud assembly**, given the
*same* depth, poses, and intrinsics feeding both sides. It is not, and
is not represented here as, **true geometric accuracy against the
physical structure** -- there is still no independent hand-measured
reference anywhere in this project (§4). The filtered sub-centimetre
numbers above are **not** evidence of correct building dimensions;
they are evidence that, once genuinely non-representative input depth
values (the exterior doorway readings) are excluded by an explicit,
caller-chosen bound, this checkpoint's math agrees with RTAB-Map's own
pipeline to within the precision the official cloud's own voxel
filtering already allows for. Both the raw and filtered numbers above
are reported side by side specifically so neither can be read in
isolation as "the" accuracy figure.

### 3.5 Multi-scan architecture: verified reusable, not scan-specific

- **No hardcoded scan name in production logic**: `grep -rn "NEED NI
  WAKS\|JOHN RICK BARRACKS" backend/observations/*.py` returns matches
  only inside docstrings/comments (pointing to the relevant doc files,
  or a single illustrative example in a comment) -- **zero** matches
  inside any conditional, default-argument value, or other executable
  logic.
- **New tests prove reusability directly, not just by claim**:
  `TestMultiScanReusability` in `test_pixel_observation.py` builds two
  `RegisteredFrame`s with deliberately different resolutions,
  intrinsics, and scan/session identifiers (named generically --
  `structure_one`/`structure_two` -- never a real scan's name) and
  confirms both independently produce correct, *different* 3D points
  from the same pipeline code.
- **Project/scan/frame mismatches fail safely, confirmed by test**:
  `require_consistent_scan()` raises `RegisteredFrameError` for two
  frames from different `source_session_id`/`scan_id` pairs;
  `observe_pixel(..., expected_frame_id=...)` returns the explicit
  `UNMATCHED_FRAME` status (never a point) when the requested id
  doesn't match the frame actually given.

### 3.6 Overall test summary (corrected)

- **91 → corrected to 60** new tests in this checkpoint's original
  commit (`8c771a3`); **+4** more added during this final review
  (strengthened `max_depth_mm` tests, multi-scan reusability tests).
- **Full backend suite, fresh run**: **910 tests, 0 failed, 25
  skipped** (846 baseline + 60 + 4).
- **Frontend**: **63/63 Vitest tests pass**, `npm run build` succeeds
  (same pre-existing >500KB chunk-size advisory as before, not an
  error). The website itself was not changed in this round either.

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
- **This scan's depth data contains real exterior readings through an
  open doorway** (§3.2) concentrated near its map-split boundary --
  corrected from "outlier"/"noise" to its actual, investigated cause.
  No default plausible-depth-range constant is baked into this package
  -- `max_depth_mm` is opt-in, caller-supplied, and explicitly
  documented as a trial value (§3.3), because a sensible bound is
  scan-specific and this package does not have the standing to declare
  one universally. A future caller (e.g. a measurement or recognition
  pipeline built on this layer) must decide and supply that bound
  deliberately.
- **No AI-assisted recognition exists.** `Detection2DReference` is a
  reference container only; no model, no weights, no detection logic.

## 5. Full regression results

- Python: `python -m unittest discover -s backend/tests -t backend -p
  "test_*.py"` → **910 tests, 0 failed, 25 skipped** (fresh run,
  this review; see §3.6 for the reconciliation).
- Frontend: `npm test -- --run` → **63 passed (63)**; `npm run build`
  → succeeds (pre-existing chunk-size advisory only). Re-confirmed
  during this review; the website was not touched.

## 6. Local commit hashes

- Baseline before Virgin 9 work: `ce4f3ab`.
- This checkpoint's original commit: `8c771a3`.
- This final-review correction's commit: the commit this corrected
  document ships with (test strengthening + this document's
  corrections; no production-code behavior change beyond what §3.3
  already describes).

## 6a. GO / NO-GO recommendation for the next development checkpoint

**Conditional GO**, scoped specifically to continuing to build on this
geometric observation layer -- not a GO for push/merge (not requested
this round) and not a GO for Virgin 9's structural-recognition/YOLO
milestone (a separate, unstarted piece of work per the terminology
note at the top of this document):

- **GO** on: using `backend/observations/` as the foundation for
  further geometric prototyping, now with higher confidence than the
  original commit warranted -- the depth-anomaly investigation (§3.2)
  replaced an unverified "noise" assumption with a concrete, evidenced
  cause, and the broader audit (§3.4) confirms sub-centimetre
  self-consistency across 1,950 pixels spanning both map segments,
  not just the original 32-pixel sample.
- **GO** on: treating `max_depth_mm` as a real, tested, honestly-
  documented tool for excluding non-representative depth readings in
  future work on this or other scans -- but every future use must
  state its own chosen value and justification, exactly as this round
  did, never inherit "4000" as an assumed default.
- **NO-GO**, unchanged from every prior report in this series: on
  treating any nearest-neighbor or residual figure in this document as
  proof of physical measurement accuracy. The hand-measured
  control-point experiment proposed in
  `docs/registration_readiness_need_ni_waks.md` §6 still has not been
  run, and nothing in this review substitutes for it.
- **NO-GO** on starting YOLO training, structural-component
  recognition, or Virgin 9's originally-defined scope (per
  `docs/scandalo_no_db_sprint_handoff.md`) -- none of that was in
  scope this round and none of it was started.
- **NO-GO** on push or merge -- not requested, not performed.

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
