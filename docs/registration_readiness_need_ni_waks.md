# Registration-Readiness Report — "NEED NI WAKS.db"

**Status: integrity/readiness audit only, this session. No Virgin 9
implementation, no YOLO training, no measurement-engine changes, no
push/merge.** Builds on `docs/db_audit_need_ni_waks.md` and
`docs/db_extraction_report_need_ni_waks.md` (latest commit `ea78bf9`).
Full per-node detail lives in the git-ignored
`scans/processed/need_ni_waks/node_coverage_manifest.json`; this
document is the sanitized summary.

## 0. Scan identity — still unverified

Unchanged: nothing here confirms which physical structure was
scanned, and this file is never treated as, or mixed with, any other
named scan (including "JOHN RICK BARRACKS") unless the project owner
confirms identity.

## 1. Source database protection

- **Original re-verified byte-identical**:
  `C:\Users\PC\Downloads\NEED NI WAKS.db` SHA-256
  `0CDCC9BB903D975DA1E0B098422CE9E88D9D31D1D6A760C7FFDBBFB8A8B86ECF`
  — unchanged from every prior check this session and the last.
- **No tool was run directly against the original this session.**
  All commands targeted either the existing working copy (now set
  read-only on disk, see the prior report) or freshly-made disposable
  copies created specifically for the isolation test below.

### 1.1 The five header-byte changes — explained with authoritative evidence, not guessed

Fetched SQLite's own file-format specification
([sqlite.org/fileformat2.html](https://www.sqlite.org/fileformat2.html))
for the precise meaning of each of the 5 offsets found to differ
(27, 43, 95, 98, 99 — all inside the fixed 100-byte SQLite header):

| Offset (spec) | Field (spec's own name) | Spec's own description |
|---|---|---|
| 24–27 | File change counter | "incremented whenever the database file is unlocked after having been modified" |
| 40–43 | Schema cookie | "incremented whenever the database schema changes" |
| 92–95 | Version-valid-for number | "the value of the change counter when the version number was stored" |
| 96–99 | `SQLITE_VERSION_NUMBER` | "the SQLite library that most recently modified the database file" |

Reading the exact 4-byte integers (not just noting which bytes
differed) gives a complete, numeric explanation:

| Field | Original | Working copy (after last session's 5 tool runs) |
|---|---|---|
| Change counter | 961 | 965 (+4) |
| Schema cookie | 21 | 25 (+4) |
| Version-valid-for | 961 | 965 (+4, tracks change counter exactly, as the spec says it must) |
| SQLite library version | `3054000` → 3.54.0 | `3051002` → 3.51.2 |

- **Change counter / version-valid-for (+4 each, in lockstep, exactly
  as the spec requires)**: the file was write-unlocked 4 times across
  last session's 5 tool invocations.
- **SQLite library version differs** because the file's original
  writer (whatever app/build produced it) last wrote it with SQLite
  3.54.0, while this machine's installed RTAB-Map 0.24.2 Windows build
  bundles SQLite 3.51.2 — the version-number field simply records
  "last writer's library version," which changed to ours the moment
  any of our tools wrote to the file, not a hidden behavior.
- **Schema cookie (+4) is the one finding that needed real
  verification, not just offset-matching**: the spec says this field
  changes only when "the database schema changes," yet
  `docs/db_extraction_report_need_ni_waks.md` already confirmed no
  table or index differs between the original and the working copy.
  **Resolved empirically**: `sqlite_master` was enumerated directly
  from both the pristine original (opened `mode=ro`) and the working
  copy — **identical 20 tables/indexes, zero differences either
  direction.** This means 4 schema-level DDL events occurred during
  last session's tool use, but each one's net effect was reverted
  before the file was closed (e.g. a scratch/temporary helper table or
  index created and dropped within the same run) — SQLite's schema
  cookie is a monotonic counter that is never decremented even when a
  DDL operation's effect is later undone in the same session, so a
  "+4, net content unchanged" result is fully consistent with the
  spec's own documented behavior, not a contradiction of it.

### 1.2 Which commands modify the database — isolated empirically, not assumed

Per the explicit instruction not to assume the exporter is read-only
just because geometry looked unchanged: **5 fresh, disposable copies**
were made directly from the pristine original (never the working
copy), and exactly **one command** was run against each, in isolation,
with before/after hashes and header-field reads:

| Copy | Command | Result |
|---|---|---|
| A | `rtabmap-info.exe "<db>"` | **Unchanged** (byte-identical to original) |
| B | `rtabmap-export.exe --images_id ...` | Changed: change_counter 961→962, schema_cookie 21→22 |
| C | `rtabmap-export.exe --poses --poses_camera --opt 2 ...` | Changed: **identical resulting hash to B** |
| D | `rtabmap-export.exe --cloud --mesh --texture --opt 2 ...` | Changed: **identical resulting hash to B and C** |
| E | (no command run — control) | Unchanged, confirms the copy/hash process itself introduces no drift |

**Conclusion, now evidence-based rather than assumed**:
`rtabmap-info.exe` never writes to the database, under any use
observed. `rtabmap-export.exe` **always** performs exactly one fixed,
deterministic, metadata-only write (change counter +1, schema cookie
+1) on every invocation, **regardless of which export flags are
given** — the three very different workloads (image export, pose
export, full cloud+mesh assembly) all produced byte-identical
resulting files. This fully explains the prior session's "+4" as four
separate `rtabmap-export` invocations (`--images_id`, two `--poses...`
runs, and `--cloud --mesh --texture`) — `rtabmap-info` was the fifth
command and contributed nothing. The disposable test copies (~700 MB)
are left at
`scans/processed/need_ni_waks/isolation_test/` (git-ignored) for the
project owner to delete manually; this session's own cleanup attempt
was blocked by this environment's own destructive-command safeguard,
not left in place by choice.

### 1.3 Going forward

- The existing working copy (`scans/original/NEED NI WAKS.db`) is
  already set read-only on disk from the prior session.
- **Recommendation adopted for this session and proposed for all
  future ones**: any further `rtabmap-export`/`rtabmap-info` run
  should target a **freshly-made, disposable copy**, never the
  canonical working copy directly — exactly the pattern used for the
  isolation test above. The working copy stays a stable, known
  reference point; disposable copies absorb whatever metadata-only
  writes the tools make.
- The original was not, and will not be, repaired or modified — there
  is nothing to repair; its own hash has never changed.

## 2. Frame/pose coverage

Full reconciliation, from a machine-generated manifest
(`scans/processed/need_ni_waks/node_coverage_manifest.json`, git-ignored
— contains per-node real timestamps, so it stays out of version
control per this round's instruction; this table is the sanitized
summary):

| Category | Count | Node IDs |
|---|---|---|
| Total nodes in database | 464 | 1–464, contiguous (confirmed in the original audit) |
| Have RGB + depth + confidence + calibration export | 443 | all except the 21 below |
| Have an **optimized** pose (`--opt 2`) | 444 | all except the 20 below |
| Have a **raw odometry** pose (`--opt 3`) | 443 | all except the 21 below |
| Have a `Data.scan` (sparse ICP point set) | 457 | all except 7: `23, 67, 78, 106, 360, 366, 396` |
| **Fully usable for a future projection experiment** (image **and** optimized pose both present) | **443** | all except the 21 below |

**Exact missing/unmatched IDs** (sanitized — bare integers only, no
timestamps, consistent with the instruction to keep source-timestamp
detail in the git-ignored manifest):

- **Missing image export AND missing optimized pose** (20 ids, the
  same set in both categories): `67, 78, 132, 136, 187, 188, 196, 202,
  219, 239, 244, 284, 328, 335, 337, 340, 367, 368, 369, 370`.
- **Missing image export AND missing odometry pose, but present in the
  optimized pose set**: `464` only — the last node in the sequence.
  Its raw `Data.image`/`Data.depth` blobs were independently confirmed
  present and valid in the original byte-level audit, so this is the
  export/odometry tooling's own behavior on the terminal node, not
  evidence of corruption in the source file. Not further investigated.
- **Missing `Data.scan` only** (distinct set, barely overlapping the
  above): `23, 67, 78, 106, 360, 366, 396` — only `67` and `78` appear
  in both lists; the rest don't overlap. No single explanation covers
  both gaps; not investigated further, reported as two separate,
  unexplained small gaps rather than one.

**Unavailable poses vs. unavailable RGB/depth — kept distinct, not
conflated**: the 20-id gap affects image export and optimized-pose
export identically, but node 464 shows these are *not* the same
failure mode (pose present, image absent) — confirming the manifest's
per-category tracking (rather than a single "usable/not usable" flag)
was the right design for this question.

### 2.1 `map_id` segmentation — checked with real numbers, not joined silently

The raw pose-graph data confirms the two `map_id` segments (`0`:
nodes 1–437, `1`: nodes 438–464, from the ~174-second tracking-loss
gap already found in the original audit) are **not** in a shared
coordinate frame at the raw level, and **are** reconciled only in the
globally optimized output:

| | Node 437 (last of `map_id=0`) | Node 438 (first of `map_id=1`) | Step size |
|---|---|---|---|
| Raw `Node.pose` translation (local odometry frame) | `(1.6966, -1.1541, 0.3465)` | `(1.9463, 4.7201, 0.6545)` | **~5.87** in Y — a physically impossible instantaneous jump if these were one continuous frame |
| `--opt 2` optimized camera pose (global frame) | `(1.725, 4.080, 0.761)` | `(1.950, 4.719, 0.669)` | ~0.65 — a small, smooth, physically ordinary step |

**This is the concrete evidence, not an assumption, that**: (a) raw
`Node.pose` values must never be concatenated across this `map_id`
boundary as if continuous — they are each a separate local odometry
origin; (b) the `--opt 2` optimized poses genuinely are a single,
internally-consistent frame spanning both segments, confirmed by this
specific before/after pair rather than inferred from link counts
alone. Any future work spanning both segments must use the optimized
poses, never raw `Node.pose`, for exactly this reason.

## 3. Calibration and alignment

### 3.1 Intrinsics-to-image correspondence — verified exhaustively, not sampled

Every one of the 443 exported calibration YAML files was checked
against its corresponding RGB JPEG, not just a handful: for each id,
the YAML's `camera_name` was compared to the filename id, and the
YAML's `image_width`/`image_height` were compared to the JPEG's own
SOF-marker-decoded pixel dimensions (parsed independently, not read
from any metadata the exporter wrote). **0 mismatches across all 443
ids.** Every depth export was also independently checked: all 443 are
uniformly `192×256`, 16-bit grayscale — no outliers.

### 3.2 RGB/depth resolution relationship and registration

- RGB is uniformly `720×960`; depth is uniformly `192×256` — an exact
  `3.75×` ratio on both axes, confirmed across the full 443-id set
  (not a sample).
- The exported calibration's `image_width`/`image_height` match the
  **RGB** resolution, not depth's — so this `camera_matrix` is the RGB
  camera's intrinsics; using it directly against depth-image pixel
  coordinates would require the standard scale-down (divide `fx, fy,
  cx, cy` by 3.75), which is a known, standard technique but was
  **not implemented or verified here** (that would be the first step
  of pixel-to-3D projection, explicitly out of scope this round).
- **Whether RTAB-Map treats iPhone-LiDAR depth as already registered to
  RGB, or re-registers it internally, is not stated in any official
  RTAB-Map documentation found this session.** A targeted search of
  the RTAB-Map wiki (`Depth-Calibration`, `Installation` pages) and
  `CameraModel.h`'s own doc comments turned up a `rectifyDepth()`
  method (for undistorting raw depth using precomputed maps, with a
  code comment citing a "Kinect2 CPU depth registration
  implementation") and a tutorial-specific assumption ("we assume ...
  RGB and depth images are already rectified and registered") that is
  scoped to a different calibration workflow, not a general statement
  about this sensor path. **This is reported as "not stated," not
  resolved by assumption.**
- **Stronger, direct evidence specific to this file**: the official
  `--cloud` export (§6, prior report) produced a point cloud with
  **per-point color** (`has_colors: True`, re-confirmed this session).
  That could only happen if RTAB-Map's own code correctly mapped each
  depth-derived 3D point back to the right RGB pixel using this file's
  own calibration — meaning the real question ("does RGB/depth
  alignment work for this file") already has a positive, functional
  answer that does not depend on finding the right paragraph in
  RTAB-Map's documentation. **This functional result is treated as
  stronger evidence than the absence of a doc statement**, but it is
  evidence that RTAB-Map's own pipeline can align them — not proof
  that any future from-scratch reimplementation by this project would
  get the scaling/alignment right without doing the same work RTAB-Map
  already does internally.

### 3.3 Exported camera-pose coordinate conventions — documented, with an honest caveat about source ambiguity

Researched directly from RTAB-Map's own header-file doc comments
(`CameraModel.h`, `Transform.h`, `Signature.h`, master branch — not
pinned to the exact 0.24.2 tag, flagged as a caveat):

- **Optical/image-frame axis convention, explicitly stated**:
  `CameraModel::opticalRotation()`'s own comment: *"Image frame: x →
  right, y → down, z → forward. Robot frame: x → forward, y → left, z
  → up."* This is the OpenCV/computer-vision image-axis convention
  mapped to RTAB-Map's own robot-frame convention — **RTAB-Map's
  source never names ROS REP-103 in these comments**, though the
  target convention (`x→forward, y→left, z→up`) is the same axis
  assignment REP-103 uses.
- **This project's own decoded `local_transform` (node 1, from the
  official calibration export) is structurally consistent with that
  documented pattern** — it contains only `0`/`±1` entries and zero
  translation, i.e. a pure axis-permutation-and-sign-flip rotation,
  the same *shape* as RTAB-Map's documented default `opticalRotation`
  matrix. **It is not numerically identical to that specific default
  matrix** (the exact permutation differs — expected, since a
  handheld phone's camera mount differs from a generic desktop RGB-D
  sensor's), so this is reported as *corroborating the expected
  structure*, not as an exact match that would overclaim precision.
- **`local_transform`'s direction is ambiguous in RTAB-Map's own
  source** — reported honestly rather than resolved by guessing:
  `CameraModel.h`'s private member comment says *"Transform from
  camera to base link,"* while its own public accessor comments
  (`setLocalTransform`/`localTransform()`) say *"base frame to optical
  frame"* — the opposite direction. `Signature.h` ("3D points in
  base_link frame (with localTransform applied)") is consistent with
  the *member* comment's direction (camera→base), which is the reading
  this project should rely on if a direction must be assumed later —
  but this is RTAB-Map's own internal documentation inconsistency, not
  something resolved with full confidence here.
- **Pose-frame naming is also inconsistently documented in
  `Signature.h`**: `setPose`/`getPose`'s own comment says "odometry
  coordinate frame," while the private `_pose` member's own comment
  says "map coordinate frame" — two different frame names for
  apparently the same field. Reported as-is; not resolved.
- **Units**: the only explicit unit statement found is
  `CameraModel::project()`'s doc comment: *"Depth value at (u, v) in
  meters"* — confirming RTAB-Map's internal float-depth/projection
  convention is meters, consistent with (and now a cited source for)
  this project's existing working assumption. No explicit unit
  statement was found for pose/`local_transform` translation
  components in any of the three headers checked; `Signature.h` does
  explicitly state velocity units ("m/s", "rad/s"), which is at least
  indirectly consistent with position being in meters throughout the
  same library.

### 3.4 Matching node ID is not proof of pixel-to-3D correspondence

Stated explicitly, per the review's own caution: having the same `id`
across an RGB file, a depth file, a calibration YAML, and a pose row
proves only that the **official exporter associated them under one
id** — it does not by itself prove the geometric correspondence (that
depth pixel `(u,v)` really does correspond to the right point in 3D
and the right RGB pixel) is correct. §3.2's "cloud has color" finding
is the actual evidence for that; the id-matching alone (§2) is
bookkeeping, not registration proof. No pixel-to-3D projection code
was written or run this session.

## 4. Reconstruction and scale

- **Structural validity re-confirmed this session** (Open3D, format
  checks only): cloud `943,342` points, has per-point color, finite
  bounding box. Mesh `127,159` vertices (Open3D's reader; the exporter
  itself reported `149,961` at save time — a discrepancy noted in the
  prior report and still not investigated), `163,551` triangles,
  2 textures, finite bounding box, not watertight (expected for a
  single-pass walkthrough scan).
- **Units/coordinate-system assumption, stated separately from
  accuracy**: positions throughout this export are assumed to be in
  **metres**, based on §3.3's cited source confirmation for depth/
  projection units and the library-wide velocity-unit convention — not
  on any per-file metadata that states it outright for this specific
  database. This is a reasonable, source-grounded working assumption,
  explicitly **not** the same thing as a verified real-world scale.
- **What a physical measurement/control point must validate,
  specifically**: a real, hand-measured distance between two points
  that are both (a) visually identifiable in at least one exported RGB
  frame and (b) have valid (non-zero, high-confidence) depth at both
  locations in that frame's paired depth image. Comparing that
  hand-measured distance against the distance computed from this
  file's own depth+intrinsics for the same two pixels is the minimal
  thing that would turn "plausible millimetre values" (prior report)
  into an actually validated scale. Nothing in this database alone can
  supply that reference — `ground_truth_pose` is confirmed empty
  (original audit §5), and there is no other calibration-object or
  survey data on file.
- **This reconstruction is not treated as survey-grade geometry.**
  Every finding above that uses words like "plausible" or "consistent"
  is a structural/internal-consistency statement, never a precision or
  accuracy claim.
- **Scan identity discipline maintained**: nothing above references or
  compares against "JOHN RICK BARRACKS" or any other named scan.

## 5. Virgin 9 prerequisite checklist — PASS / BLOCKED / NEEDS VALIDATION

| Prerequisite | Status | Basis |
|---|---|---|
| Original source file integrity | **PASS** | Hash re-verified unchanged this session (§1) |
| Working-copy integrity discipline | **PASS** (with a process fix applied) | 5-byte header-only change fully explained (§1.1); exporter's write behavior isolated per-command (§1.2); working copy now read-only, disposable-copy policy adopted (§1.3) |
| RGB frame availability | **PASS, for 443/464 nodes** | §2; 21 ids have no exported image, explicitly listed, not fabricated |
| Depth frame availability + plausible scale | **NEEDS VALIDATION** | Decodes to a plausible 0.37–3.81 m range (prior report) but has no independent ground-truth check (§4) |
| Camera intrinsics per frame | **PASS, for 443/464 nodes** | Exhaustively verified against real JPEG dimensions, 0 mismatches (§3.1) |
| Camera extrinsics (`local_transform`) | **NEEDS VALIDATION** | Structurally plausible and constant across frames, but RTAB-Map's own source is ambiguous about its exact direction (camera→base vs base→optical) (§3.3) |
| Pose availability (optimized, global frame) | **PASS, for 444/464 nodes** | §2; confirmed via the tool's own "Loading optimized poses from database" log line, cross-validated against independently-decompressed `Admin.opt_ids` |
| Pose-frame consistency across the `map_id` split | **PASS for optimized poses; BLOCKED for raw odometry poses** | §2.1 — concrete before/after numbers, not assumed |
| RGB/depth pixel alignment | **NEEDS VALIDATION** | No official documentation found confirming registration for this sensor path; strong but indirect functional evidence (colored cloud) exists (§3.2) |
| Node-ID matching as proof of geometric correspondence | **BLOCKED — explicitly not proof** | §3.4; stated as a limitation, not attempted to be resolved here |
| Reconstruction structural validity | **PASS** | §4, re-confirmed in Open3D |
| Reconstruction absolute scale/accuracy | **BLOCKED — no independent reference exists in this file** | §4; requires an external physical measurement (see §6) |
| Scan identity | **BLOCKED — not confirmed, and not needed for the above** | §0; everything above was established without relying on scan identity |

## 6. Minimal proposed first pixel-to-3D validation experiment (not implemented)

A single, small, falsifiable check, deliberately scoped smaller than
any part of Virgin 9 itself:

1. **Pick one node id from the 443 "fully usable" set** (§2) whose RGB
   frame shows two features whose real-world distance could plausibly
   be hand-measured later (e.g. two corners of the same visible
   surface, an edge-to-edge span) — chosen by the project owner, who
   can see the actual image content; not chosen here.
2. **For that one frame only**: using the frame's own exported
   depth PNG (already in verified-plausible millimetres) and its own
   exported `camera_matrix`, compute the 3D position of each of the
   two chosen pixels via the standard pinhole back-projection formula
   — this is new, throwaway validation code, explicitly not a change
   to `backend/measurements`' existing engine, and explicitly not run
   this session.
3. **Compute the straight-line distance** between those two computed
   3D points.
4. **Compare three numbers**: (a) that computed distance, (b) the
   distance between the same two points as they appear in the
   assembled `NEED NI WAKS_cloud.ply`/mesh (an internal-consistency
   check between the single-frame and multi-frame reconstructions),
   and (c) a real tape-measure distance between the same two physical
   points on the actual structure, if and when the project owner can
   obtain one.
5. **Decision rule, stated in advance**: (a) vs (b) agreeing closely
   would show internal self-consistency (still not real-world
   accuracy). (a)/(b) vs (c) agreeing within a stated tolerance would
   be the first genuine, external validation of absolute scale this
   project has ever had for this file. Disagreement would be reported
   as a finding, not adjusted away.

This stays well short of Virgin 9: it is one pixel pair, one frame,
read-only computation, no model, no training, and is explicitly a
proposal for the next review, not something run this session.

## 7. What was and wasn't touched this session

- No file under `backend/`, `website/`, or any existing test was read,
  modified, or depended upon.
- No row, blob, or schema in the original or working-copy database was
  modified by this session's own actions (the exporter's incidental
  header-only writes happened during the *prior* session's extraction
  run, isolated and explained in §1, not repeated here against either
  the original or the working copy).
- `scans/processed/need_ni_waks/node_coverage_manifest.json` (new,
  git-ignored, contains real per-node timestamps) and
  `scans/processed/need_ni_waks/isolation_test/` (new, git-ignored,
  disposable test copies — left for manual cleanup) were added. No
  scan data, image, mesh, cloud, or manifest was committed.
