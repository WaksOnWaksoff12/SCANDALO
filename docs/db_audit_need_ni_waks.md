# Database Audit — "NEED NI WAKS.db" (recovered RTAB-Map database)

**Status: read-only audit, this session. No extraction, registration, or
AI work was performed. Nothing was pushed or merged. The original file
is unmodified.** See `docs/scandalo_no_db_sprint_handoff.md` §11 for the
pre-audit context this follows up on.

## 0. Scan identity — explicitly unverified

Per standing instruction: **this database's filename
("NEED NI WAKS") is not treated as confirming which physical structure
was scanned.** Nothing in this audit establishes or assumes scan
identity. It is referred to only as "the recovered `.db`" below.

## 1. Provenance and integrity

- Original file: `C:\Users\PC\Downloads\NEED NI WAKS.db`, provided by
  the project owner this session. Left untouched throughout.
- Size: 142,331,904 bytes (~135.7 MiB).
- SHA-256 (verified identical for both the original and the working
  copy): `0CDCC9BB903D975DA1E0B098422CE9E88D9D31D1D6A760C7FFDBBFB8A8B86ECF`
- Copied to `D:\SCANDALO\scans\original\NEED NI WAKS.db`. Confirmed
  git-ignored (`git check-ignore -v` resolves it to the existing `*.db`
  rule in `.gitignore`; `git status` shows nothing for it).
- All inspection below opened the file via SQLite's own read-only URI
  mode (`file:...?mode=ro`), which cannot write back to the database
  even on a bug in the inspection code itself.
- `PRAGMA integrity_check` and `PRAGMA quick_check`: both **`ok`**.
- `Admin.version` (RTAB-Map's own schema-version field): **`0.24.2`**,
  confirming the previously reported schema version against the live
  file, not just a prior claim.

## 2. Schema and row counts (all independently re-confirmed this session)

| Table | Rows | Role (from the DB's own `CREATE TABLE` comments) |
|---|---|---|
| `Data` | 464 | Per-frame RGB/depth/calibration/scan blobs |
| `Node` | 464 | Per-frame pose graph node (pose, ground_truth_pose, stamp, map_id) |
| `Link` | 1,445 | Pose-graph edges (odometry + loop closures) |
| `Statistics` | 464 | Per-node internal RTAB-Map statistics blob |
| `Feature` | 163,233 | ORB/BoW keypoint descriptors (SLAM bookkeeping) |
| `Word` | 118,811 | Visual-vocabulary words (SLAM bookkeeping) |
| `GlobalDescriptor` | 0 | Unused in this session |
| `Admin` | 1 | Whole-database metadata + RTAB-Map's own optimized output (§6) |
| `Info` | 3 | Internal memory-management stats (not scan content) |

This matches the previously reported counts (464 RGB/depth/calibration/
pose, 1,445 links) exactly, now confirmed directly against the file
rather than taken on faith.

`Data.id` and `Node.id` both run 1–464 contiguously with no gaps, and
every `Node.id` has a matching `Data.id` and vice versa (0 orphans
either direction).

## 3. RGB and depth frames

- **RGB (`Data.image`)**: real JPEG for all 464/464 rows (verified by
  JPEG SOF-marker parsing, not just the `FFD8` magic bytes). Every
  frame decodes to the same pixel size: **720×960** (portrait). File
  sizes range 68,679–253,525 bytes (avg ~137 KB).
- **Depth (`Data.depth`)**: real PNG for all 464/464 rows. Every frame
  is the same pixel size: **192×256** — exactly 1/3.75 of the RGB
  resolution on both axes, consistent with a genuinely paired, fixed-
  ratio RGB/depth capture (not a coincidence across 464 independently
  checked frames).
- **No missing or malformed RGB/depth frames** — 0/464 NULL, every one
  parses as a structurally valid image of the expected, constant size.
- `Data.scan` (RTAB-Map's own per-node sparse point cloud, separate from
  the depth image) is NULL for 7 of 464 frames (ids 23, 67, 78, 106,
  360, 366, 396), scattered, not clustered at any particular point in
  the sequence (e.g. not at the map-split point in §5). This looks like
  an ordinary "this frame produced no usable scan points" condition
  RTAB-Map handles natively, not file corruption — but it was not
  investigated further, since `Data.scan` is not the depth image and is
  not required for the depth-image-based pipeline this audit otherwise
  looked at.

### 3.1 Important finding — depth is NOT a plain 16-bit grayscale PNG

Every one of the 464 depth PNGs has **`color_type=6` (RGBA), 8 bits per
channel** (confirmed directly from each PNG's own `IHDR` chunk, not
assumed) — not the single-channel 16-bit grayscale PNG that is the
*common* RTAB-Map convention and that the original verbal report
("464 depth PNG records") could easily be misread as implying.

Decoding one full frame (`Data.id=1`) and inspecting the raw channel
bytes:

- **Blue is 0 and Alpha is 63 for every pixel, in every row checked.**
  They carry no information — likely fixed filler required by the RGBA
  PNG container, not data.
- **Red and Green vary together in exactly the pattern of a 16-bit
  value split into a high byte and a low byte**: Green cycles through
  its full 0–255 range while Red changes by ±1 exactly when Green
  wraps past 0/255 — the textbook signature of `value = (Red << 8) |
  Green`. This was confirmed by direct inspection of a 4×4 pixel patch
  showing the wrap-and-carry pattern explicitly, not inferred from
  summary statistics alone.
- Decoded this way, frame 1's per-pixel values range **14,240–52,704**
  (unitless integer, before any scale is assumed). There is no
  anti-correlation between these values and the companion
  `depth_confidence` map's two values (50="low", 100="high") in this
  frame — both confidence levels cover a similarly wide value range, so
  confidence does not obviously flag a distinct "sentinel/invalid"
  depth band in this sample.

**What this means, stated carefully:**

- The `(Red<<8)|Green` 16-bit decoding is well-evidenced (reproducible
  byte-level pattern, not a guess from one lucky pixel).
- **The real-world scale of that 16-bit number is NOT established.**
  If it is millimetres (RTAB-Map's usual desktop-build convention),
  frame 1's range is ~14.2–52.7 m, which is too large for a typical
  single room but not implausible for a large prefab structure (a
  warehouse/hangar/barracks interior, consistent with SCANDALO's stated
  subject matter) — or the true unit could be 0.1 mm, centimetres, or
  something else entirely specific to whatever app/export path wrote
  this file. **No scale was assumed or chosen here.** Confirming it
  requires either (a) a known physical reference distance measured by
  hand in the real structure, or (b) consulting the exact encoder
  (RTAB-Map iOS app version, or whatever tool wrote this `.db`) for its
  documented depth-PNG packing convention. Neither was available this
  session.
- `depth_confidence` itself decodes cleanly and unambiguously: it is a
  zlib-compressed, 49,152-byte (= 192×256×1) buffer of raw bytes, every
  one of which is exactly `50` or `100` — matching the schema comment
  ("low=0 high=100") well enough in spirit, confirmed structurally.

## 4. Camera calibration (`Data.calibration`)

- Every one of the 464 rows has a non-NULL blob, and **every blob is
  exactly 164 bytes** — a fixed-size record, not a variable-length
  serialization, across all 464 frames.
- Two integer fields were positively identified by cross-checking
  against the independently-decoded JPEG pixel size (§3), not assumed
  from memory of RTAB-Map's source: a 4-byte little-endian integer
  **`720`** at byte offset 16 and **`960`** at byte offset 20 — i.e.
  this blob does carry the same width/height as the actual RGB frame,
  confirming it is a real per-frame camera-model record and not
  placeholder/zeroed data.
- Byte offsets 40–91 vary slightly from frame to frame, in a narrow
  numeric band once reinterpreted as 32-bit floats (values clustered
  around 3.85–4.19) — a pattern consistent with a lens that is subtly
  refocusing/re-metering frame to frame (plausible for an iPhone RGB
  camera), but **this was not confirmed as fx/fy/cx/cy** — that would
  require either RTAB-Map's own `CameraModel::serialize()` source or an
  authoritative RTAB-Map tool to decode correctly, neither consulted
  this session.
- Byte offsets 112–160 are **constant across all 464 rows** (a fixed,
  frame-independent region), as expected for a camera-to-device
  extrinsic transform — but the simplest 3×4-matrix groupings tried did
  not produce a clean, internally-consistent rotation matrix (the
  orthonormality check failed under every ordering tried). **No
  extrinsic/local-transform values are reported here as established.**
  Per the explicit instruction not to invent intrinsics or extrinsics,
  byte-offset guessing was stopped at this point rather than continued
  speculatively.
- **Bottom line: calibration decoding is only partially and cautiously
  reverse-engineered (width/height only, verified). fx/fy/cx/cy and the
  local (extrinsic) transform are NOT decoded or verified. Camera
  registration (mapping a depth pixel to a real 3D point in the pose
  graph's frame) is NOT currently feasible without either (a) RTAB-Map's
  own source/tooling to decode this blob authoritatively, or (b) using
  RTAB-Map's own already-computed output instead (§6), which sidesteps
  this problem entirely.**

## 5. Pose graph (`Node`, `Link`)

- `Node.pose` and `Node.ground_truth_pose` are both exactly 48 bytes
  (12×float32) for every row, matching the documented "3×4 float"
  layout. Decoding `Node.pose` as a row-major 3×4 matrix produces
  plausible, non-degenerate rotation+translation matrices (the
  rotation-like 3×3 sub-block's rows have magnitude close to 1, as a
  real rotation matrix row should) — this is a positive, if informal,
  sanity check.
- **`Node.ground_truth_pose` decodes to all-zero for every row sampled
  (ids 1, 232, 464, and verified structurally non-NULL for all 464).**
  This is not real ground truth — it is an empty/unset placeholder.
  **No ground-truth pose data exists in this file**, despite the column
  being "populated" at the byte-length level. This directly matters for
  §11 of the prior handoff and for Phase 6 (comparison against physical
  measurement) — there is no built-in reference trajectory to validate
  against from this file alone.
- `Node.stamp` is strictly non-decreasing across the full 464-row
  sequence by `id` order (0 out-of-order steps), spanning
  **2026-12-01 09:25:23 UTC to 2026-12-01 09:36:08 UTC** (~10 min 45 s).
  Inter-frame gaps are ~1.0–1.4 s typically, except for **one 174-second
  gap between `Node.id=437` and `438`**.
- **`Node.map_id` changes from `0` to `1` at exactly that same gap**
  (nodes 1–437 are `map_id=0`; 438–464 are `map_id=1`). This is RTAB-Map's
  own signal that tracking was lost and a new local map was started
  after a ~3-minute pause, not a data-corruption artifact.
- **The two map segments are reconnected**: 5 `Link` rows directly
  connect a `map_id=0` node to a `map_id=1` node (4 of type `1` =
  `kGlobalClosure`, 1 of type `2` = `kLocalSpaceClosure`), meaning
  RTAB-Map's own loop-closure detector found a real geometric match
  between the two segments. This is evidence the graph *can* be placed
  in one consistent frame by RTAB-Map's optimizer — whether that
  optimization was actually run and is trustworthy is addressed in §6,
  not assumed here.
- `Link.type` distribution: `0`(Neighbor)=858, `1`(GlobalClosure)=14,
  `2`(LocalSpaceClosure)=23, `4`(UserClosure)=86, and **`9`=464** (one
  per node). Type `9` is **not** one of the values named in this
  database's own `CREATE TABLE Link` comment (which lists 0–8 only) —
  flagged here as an open question rather than guessed at (possibly a
  link-type value added in a later RTAB-Map version than the comment
  was written for; not confirmed).
- `Link.transform` and `Link.information_matrix` are non-NULL for all
  1,445 rows — no missing edge data.
- A coordinate-free sanity number only (explicitly **not** a distance
  claim, since units are unverified): treating `Node.pose`'s
  translation components as raw numbers, straight-line start-to-end
  displacement is ~4.34 (unverified units), and the summed
  frame-to-frame path length across all 464 nodes is ~102.7 (unverified
  units) — reported only to show the trajectory is neither a single
  point nor an absurd outlier, not as a measurement.

## 6. RTAB-Map's own precomputed optimized output (`Admin` table) — significant finding

The `Admin` table (always exactly 1 row) already contains a **complete,
non-empty, textured mesh** that RTAB-Map itself generated and saved
into this file, separate from the raw per-frame `Data`/`Node` tables:

| Field | Present? | Compressed size |
|---|---|---|
| `opt_cloud` (optimized point cloud) | yes | 1,785,466 bytes |
| `opt_ids` (node ids contributing to it) | yes | 663 bytes |
| `opt_poses` (the optimized pose for each contributing node) | yes | 19,934 bytes |
| `opt_polygons` (mesh triangle indices; `opt_polygons_size=3`) | yes | 506,846 bytes |
| `opt_tex_coords` (UV texture coordinates) | yes | 1,059,426 bytes |
| `opt_tex_materials` (texture atlas image) | yes | 4,648,213 bytes |
| `opt_last_localization` (3×4 float, 48 bytes decompressed) | yes | 48 bytes |
| `preview_image` | yes | 257,630 bytes |
| `opt_map` (2D occupancy grid) | no (NULL) | — expected: not a 2D-nav scan |
| `dictionary_index` | no (NULL) | — |

**This was identified by presence/size only — none of these compressed
blobs were decompressed or decoded this session**, since doing so
crosses from inspection into extraction, which the approved scope for
this audit explicitly deferred. But the implication is important
enough to flag now rather than wait: **whatever application wrote this
`.db` already ran RTAB-Map's own graph optimization, meshing, and
texturing pipeline before saving it.** If that pipeline's output can be
decoded with RTAB-Map's own tools (its official desktop app,
`rtabmap-databaseViewer`, or its documented export functions), it would
very likely already include globally-consistent optimized poses for
every node (`opt_poses`/`opt_ids`) — which would resolve §5's two-map-
segment concern far more reliably than re-deriving it from the raw
`Node.pose` values ourselves. This changes the shape of §9's proposed
next step.

## 7. Scan identity, again

Nothing decoded in this audit — filenames, timestamps, image content,
or metadata — was used to infer or confirm which physical structure was
scanned. The scan date decoded from `Node.stamp` (2026-12-01, UTC) is
reported as a fact about the file's internal timestamp field only, not
as confirmation of anything about the real-world scanning session.

## 8. Corrupt or missing records — summary

- **Nothing found that indicates file corruption.** `PRAGMA
  integrity_check`/`quick_check` both pass; every RGB/depth blob in all
  464 rows parses as a structurally valid, correctly-sized image; every
  `Node`/`Data` id has its counterpart; no orphaned foreign keys found
  in the `Node`↔`Data` relationship.
- The only "missing" items found are **expected-shape gaps, not
  corruption**: 7/464 `Data.scan` NULLs (§3), and the all-zero
  `ground_truth_pose` (§5) — the latter is a real, if easily
  misread, finding: the column is "filled in" at the byte level but
  carries no real ground-truth data.
- One unexplained-but-benign anomaly: `Link.type=9`, undocumented in
  this file's own schema comment (§5).

## 9. Proposed next steps (not started — for review)

In order of how directly they follow from what this audit found,
weakest assumptions first:

1. **Try RTAB-Map's own official tooling first**, on the working copy
   only, before any custom decoding: specifically, whether RTAB-Map's
   desktop database viewer or its documented export command can read
   `scans/original/NEED NI WAKS.db` and export the already-optimized
   mesh/cloud from §6 (`opt_cloud`/`opt_polygons`/`opt_tex_*`) to a
   `.ply`/`.obj`. This would give a real, RTAB-Map-generated 3D model to
   bring into the existing Open3D pipeline **without** this project
   ever having to re-implement camera registration, depth-scale
   recovery, or pose-graph optimization itself — all three of which
   this audit found to be currently unverified/infeasible to do
   ourselves safely (§4, §6). This needs RTAB-Map Desktop or its CLI
   installed — not yet done, not yet approved.
2. **Independently of (1)**, if a known physical reference distance in
   the real structure becomes available (e.g. a hand-measured wall
   length), it would let a future session empirically test the "depth
   = `(R<<8)|G`, scale unknown" finding from §3.1 against ground truth,
   the same cautious way `docs/virgin11_handoff.md`'s comparison engine
   already requires for any PASS/FAIL dimensional claim.
3. **If (1) is not viable** (tooling unavailable), a focused follow-up
   session consulting RTAB-Map's actual C++ serialization source for
   `CameraModel`'s binary layout would be needed before attempting any
   custom depth-to-3D projection — guessing further byte offsets, as
   this audit already declined to do in §4, would risk exactly the
   "invented intrinsics" outcome the project's standing rules forbid.
4. Virgin 9 (structural recognition/YOLO) remains explicitly out of
   scope regardless of which of the above happens — nothing here
   changes that.

## 10. Impact on the existing seven feature-branch commits

**None.** This audit did not read, modify, or depend on any file inside
`backend/`, `website/`, or any existing test. The only filesystem
change made this session is the new, git-ignored
`scans/original/NEED NI WAKS.db` and this report file itself (not yet
committed — left for the project owner's review, per "stop after
reporting the audit findings").

## 11. Explicit confirmations (safety constraints from this task)

- Original file at `C:\Users\PC\Downloads\NEED NI WAKS.db`: never opened
  for writing, never modified; hash re-verified identical to the copy.
- No frame, image, or extracted data was uploaded to any external
  service — all decoding happened locally via the existing `.venv`
  (stdlib `sqlite3`, `numpy`, `open3d`); any temporary files written
  during RGB/depth decoding were local-only and deleted immediately
  after use.
- No YOLO training, no Virgin 9 projection implementation, no git push
  or merge.
- No depth scale, intrinsic, extrinsic, or coordinate-transform value
  is asserted as established anywhere in this report — every number
  that could be mistaken for one is explicitly labeled "unverified"
  above.

## 12. Follow-up verification (second session) — official tooling research + map-split registration check

Done in direct response to the project owner's review of this document.
Re-verified first, before anything new: the working copy's SHA-256 is
still `0CDCC9BB903D975DA1E0B098422CE9E88D9D31D1D6A760C7FFDBBFB8A8B86ECF`,
identical to the original at `C:\Users\PC\Downloads\NEED NI WAKS.db`,
and `git check-ignore -v` still resolves it to the `*.db` rule. Nothing
about §1–§11 above needed correction; this section only adds to them.

### 12.1 `Admin.version` is a real RTAB-Map release, not an internal-only tag

Confirmed via the project's public GitHub releases page
(github.com/introlab/rtabmap/releases): **`0.24.2` is a real, public
RTAB-Map release**, with published Windows binaries (its release notes
list Windows-binary dependency versions: OpenCV 4.13.0, PCL 1.15.0, Qt
6.10.0). This means `Admin.version` records the actual RTAB-Map
application/library version that wrote this file, not a separate
abstract "schema version" — and that a matching official Windows build
of RTAB-Map genuinely exists to try against it, rather than needing to
assume one does.

### 12.2 Depth-compression research (source-level, not memory) — still unresolved by manual decoding

RTAB-Map's own merged pull request
(github.com/introlab/rtabmap/pull/1785, "Support Inverted Depth
compression (with png or rvl)", part of the 0.24.x line) documents, in
its own description and the `Compression.h` header comments it added,
**two different depth-storage encodings**:

1. **Legacy/default path** (used whenever no depth-compression
   parameters are set): a `32FC1` (float32, meters) depth image,
   compressed losslessly into a **4-channel, 8-bit PNG** — i.e. the raw
   bytes of each float32 value written directly into the R/G/B/A
   channels.
2. **Newer, opt-in path** (0.24+ only): a 16-bit *inverse*-depth
   encoding (`depth = depthQuantA / (v - depthQuantB)`, with `v=0`
   meaning invalid), stored as a **16-bit grayscale** PNG or in a raw
   `.rvl` layout — "databases with depth images compressed in inverse
   depth format cannot be opened by rtabmap versions under 0.24."

Our file's depth PNGs are `color_type=6` (RGBA), `bit_depth=8` for all
464 frames (§3.1) — a container shape that matches path **(1)** only;
path (2)'s own documentation describes a 16-bit grayscale container,
which is a different PNG shape than what this file has. This makes
path (1) the more likely candidate **by container shape**, but shape
alone is not decoding.

**Decoding was attempted and failed to produce an internally consistent
result, so it is still not confirmed:** treating each pixel's 4
channel bytes as the raw little-endian bytes of a float32 (R=byte0 /
LSB through A=byte3 / MSB, exactly as path (1)'s own description
implies) was tried across ten frames spread through the sequence. The
result does not hold up as real scene depth:

- Several frames spread far apart in time (`Data.id` 1, 100, 232)
  produced **statistically identical** whole-frame min/max/mean/std
  (`0.5000`–`0.5034` m, mean `0.5017`, std `0.0011`) despite having
  completely different compressed byte content (confirmed by direct
  blob comparison — not duplicate files). Real scene depth should not
  coincidentally reproduce the same distribution, to four decimal
  places, from unrelated frames.
- Other frames (`Data.id` 50, 150, 200, 300, 350, 400, 450, 464) landed
  on values clustered tightly around **powers of two × small integers**
  (`0.125`, `0.5`, `2.0137≈2`, `8.0547≈8`) rather than a smooth,
  continuously varying distribution — the signature of only the
  exponent byte changing while the mantissa stays near zero, not of
  real continuous depth.

This pattern means either the channel-to-byte assignment this session
tried is not the one this specific file actually uses (a different
order/endianness than "R=LSB..A=MSB"), or this file is not actually
using path (1) at all despite matching its container shape. **No
further byte-order permutations were guessed at** — that would be
exactly the "invent a depth scale/encoding" outcome ruled out for this
project. The honest status, unchanged from §3.1 but now backed by a
documented, failed, source-informed attempt rather than an untried
hypothesis: **depth decoding is not currently achievable by manual
reverse-engineering with acceptable confidence.** This directly
motivates §9/the companion extraction plan's recommendation to use
RTAB-Map's own tooling instead of any further manual attempt.

### 12.3 Map-split registration — checked, not assumed

Per the explicit instruction not to assume the 5 loop-closure links
(§5) guarantee the two `map_id` segments are aligned: `Admin.opt_ids`
and `Admin.opt_poses` (§6) were decompressed this session (both are
zlib-compressed raw arrays of plain integers/floats — node ids and pose
matrices, not imagery, so no new photographic content was touched) and
checked directly:

- `opt_ids` lists **444 of the 464** node ids (20 are absent — ids `67,
  78, 132, 136, 187, 188, 196, 202, 219, 239, 244, 284, 328, 335, 337,
  340, 367, 368, 369, 370`; reason not investigated, flagged as a minor
  open question, not assumed to be a problem).
- Critically: **the 444 ids include nodes from *both* map segments** —
  417 from the `map_id=0` range (ids 1–437) and **all 27** of the
  `map_id=1` range (ids 438–464). `opt_poses` decompresses to exactly
  444×48 bytes (444 3×4 pose matrices), one per listed id.

This is real, positive evidence — not an assumption — that RTAB-Map's
own global graph optimizer actually ran across the ~3-minute
tracking-loss gap and produced a single merged pose set spanning both
segments, using (at least in part) the same cross-map loop-closure
links already found in §5. It does **not** mean this merged result is
physically accurate or metrically calibrated — only that it is
internally self-consistent according to RTAB-Map's own optimizer. No
independent, ground-truth, or physical check of that optimization's
correctness exists in this file (§5 already established
`ground_truth_pose` is empty/zeroed) or was performed this session.

### 12.4 `rtabmap-export` — confirmed capable of exactly what's needed, without us decoding anything

The official CLI tool's own usage text (quoted from
`tools/Export/main.cpp` in the RTAB-Map source) confirms it can, in one
official, version-matched tool:

- Export RGB images (`--images`, `--images_id`).
- Export the point cloud/mesh (`--cloud`, `--mesh`, `--texture`), with
  an explicit `--opt 2` mode: *"Use optimized poses already computed in
  the database instead of re-computing them"* — i.e. it can use exactly
  the `opt_poses`/`opt_ids` this session just confirmed exist and span
  both map segments, rather than us re-deriving registration ourselves.
- Export poses in multiple named reference frames (`--poses` for
  base/robot frame, `--poses_camera` for the camera/optical frame,
  `--poses_gt` for ground truth — which this file's own data (§5) means
  will correctly come back empty, not fabricated — and `--poses_scan`,
  `--poses_gps`), in several interchange formats (raw 3×4, TORO, g2o,
  RGBD-SLAM/ROS-style stamp+quaternion).
- Output PLY (ascii or binary) or LAS, and textured OBJ+materials for
  meshes.

None of this requires decoding the calibration or depth blob formats
ourselves — the same library version that wrote this file already
knows how to read it correctly. See the companion extraction-plan
document for the concrete, gated steps this implies.

Sources consulted this session (web, read-only, no data uploaded):
[introlab/rtabmap releases](https://github.com/introlab/rtabmap/releases),
[PR #1785](https://github.com/introlab/rtabmap/pull/1785),
[PR #1785 diff](https://github.com/introlab/rtabmap/pull/1785/files),
[tools/Export/main.cpp](https://raw.githubusercontent.com/introlab/rtabmap/master/tools/Export/main.cpp).
