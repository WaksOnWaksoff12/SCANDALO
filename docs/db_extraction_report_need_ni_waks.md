# Official RTAB-Map Extraction Report — "NEED NI WAKS.db"

**Status: official-tooling extraction, this session. All outputs live
under the git-ignored `scans/processed/need_ni_waks/` directory. Not
committed, not pushed, not merged. No pixel-to-3D projection, no
YOLO/Virgin 9 work.** Follows `docs/db_extraction_plan.md`'s gated
steps; this document reports what was actually run and found, using
real command output throughout, not assumed values.

## 0. Scan identity — still unverified

Unchanged from the prior two documents: nothing decoded or exported
this session is treated as confirming which physical structure was
scanned. Referred to only as "the recovered `.db`" below.

## 1. Official tool: acquisition, verification, installation

- **Release researched via the GitHub API** (not screen-scraped — the
  release page's asset list did not render in a plain fetch), at
  `https://api.github.com/repos/introlab/rtabmap/releases/tags/0.24.2`:
  published by **`matlabbe`** (the same maintainer account seen signing
  other `introlab/rtabmap` releases), `published_at
  2026-10-25T18:43:18Z`, repository owner **`introlab`** — the
  project's real upstream organization, not a fork.
- **7 assets published for this release.** Windows options:
  `RTABMap-0.24.2-win64.exe` (129,077,507 bytes, installer),
  `RTABMap-0.24.2-win64.zip` (174,444,249 bytes, portable archive),
  plus CUDA-enabled `.exe`/`.7z` variants (1.5–1.6 GB each). **Chose
  the plain `win64.zip`** — no CUDA, no installer (avoids any system
  change at all, satisfying "do not install unnecessary camera
  drivers, CUDA toolkits, or system components" by construction, not
  just by omission).
- **Integrity verified cryptographically, not just by size**: GitHub's
  own API publishes a `digest` field (`sha256:ceed91ae...87c1608`) per
  asset. Downloaded the file, computed its SHA-256 locally
  (`Get-FileHash`), and it matched **exactly**:
  `CEED91AEFF65BC0AAB3F475063B9F52ECB9E29C892ECB2316626A3C5887C1608`.
- Extracted (no installer run) to
  `C:\Users\PC\AppData\Local\SCANDALO-tools\RTABMap-0.24.2\` — outside
  the project directory entirely, so it can never be mistaken for
  project/scan content and needs no `.gitignore` entry of its own.
- The archive bundles `vc_redist.x64.exe` (a Visual C++ runtime
  installer). **Not run** — `rtabmap-info.exe` and `rtabmap-export.exe`
  both executed successfully without it, confirming the runtime this
  machine already has is sufficient. No system component was touched.
- **Installed version confirmed by the tool itself**
  (`rtabmap-export.exe --version`): `RTAB-Map: 0.24.2` — an exact match
  to this file's own `Admin.version`, eliminating any
  version-compatibility guesswork.
- No existing Python virtual environment (`.venv`, `.venv-ai`) was
  touched. This is a standalone native tool, invoked directly by path.

## 2. Data safety

- **Source hash re-verified before extraction**: original
  (`C:\Users\PC\Downloads\NEED NI WAKS.db`) SHA-256
  `0CDCC9BB903D975DA1E0B098422CE9E88D9D31D1D6A760C7FFDBBFB8A8B86ECF`,
  matching the prior session's record exactly.
- **Important, fully disclosed finding — the working copy was
  incidentally modified by the official tools, confined to SQLite's
  own file-header bookkeeping, not any content:**
  - After running `rtabmap-info.exe` and `rtabmap-export.exe` several
    times against `scans/original/NEED NI WAKS.db`, its SHA-256 had
    changed to `8904800D7F30FF798DAB43AE97901B4E973B322249F2D1F8DD560B35D4EAC8A9`
    — different from the original.
  - **The original file at `C:\Users\PC\Downloads\NEED NI WAKS.db` was
    re-verified immediately and is still exactly
    `0CDCC9BB...86ECF` — completely unaffected.** Only the working
    copy changed.
  - A full byte-for-byte diff (both files are the same 142,331,904-byte
    length) found **exactly 5 differing bytes, all within offsets
    27–99** — i.e. entirely inside SQLite's fixed 100-byte file header.
    Mapped against SQLite's documented header layout, every one of
    those offsets falls inside a bookkeeping field (the file **change
    counter**, the **schema cookie**, the **version-valid-for**
    counter, and the **SQLite library version number** that last wrote
    the file) — none of them is inside any table's actual row data.
  - **No table row, blob, or schema definition differs.** This is
    consistent with RTAB-Map's own tools opening the file in normal
    (not explicitly read-only) SQLite mode and committing at least one
    internal transaction on open/close — neither `rtabmap-info` nor
    `rtabmap-export`'s own `--help` output exposes a flag to force
    strictly read-only access, and none was found.
  - **Practical conclusion**: every content fact already established in
    `docs/db_audit_need_ni_waks.md` (table/row counts, schema, decoded
    image bytes, pose values) remains valid and unaffected. But this is
    reported plainly rather than silently absorbed, because "preserve
    the original unchanged" and "use read-only access when possible"
    were explicit instructions, and the tooling did not fully honor the
    second one on its own.
  - **Corrective action taken this session**: the working copy was set
    to **read-only at the filesystem level**
    (`Set-ItemProperty ... IsReadOnly $true`) immediately after the
    last extraction command, so any further tool invocation against it
    will fail outright rather than silently write again. Any future
    session should either keep that flag set or re-derive a fresh
    working copy from the (still pristine) original before further
    tool use.
- All extraction output was written under
  `scans/processed/need_ni_waks/` as instructed. Confirmed git-ignored
  (`git check-ignore -v` resolved every checked output path — the mesh,
  an RGB frame, and a poses file — to the existing `scans/processed/*`
  rule) and confirmed absent from `git status` throughout.
- Nothing extracted was uploaded anywhere.

## 3. Stage A — Exporter verification

`rtabmap-export.exe` (no arguments) was run to capture its **actual**
usage text from the installed binary — not assumed from source reading
in the prior session. The full output is saved; key points relevant to
this extraction:

- Requires at least one of `--cloud`, `--mesh`, `--poses`,
  `--poses_camera`, `--poses_scan`, `--poses_gps`, `--poses_gt`,
  `--gps`, `--images`, `--images_id`.
- `--opt 2`: *"Use optimized poses already computed in the database
  instead of re-computing them (fallback to default if optimized poses
  don't exist)"* — confirmed present, worded exactly as the prior
  session's source-reading research reported.
- `--images_id`: *"Export images with node id as file name"* — used
  instead of `--images` (stamp-named) so output filenames stay keyed to
  the same `Data.id`/`Node.id` already used throughout the audit.
- **No flag exports a raw/standalone depth or confidence image on its
  own** in the help text — they came out anyway, as a side effect of
  `--images_id` (§4), organized into labeled subfolders. This was not
  assumed; it's what was observed.
- This exact version/build's flag set matches what the prior session
  read from GitHub's source for `tools/Export/main.cpp` — no
  version-specific surprises found.

## 4. Stage B — RGB (and incidental depth/calibration/confidence) export

Command run:

```
rtabmap-export.exe --images_id --output_dir "scans\processed\need_ni_waks\images" "scans\original\NEED NI WAKS.db"
```

Output: `443 images exported!` (tool's own stdout).

`--images_id` turned out to export **four** parallel, id-named
subfolders, not just RGB:

| Subfolder | Format | Count | Notes |
|---|---|---|---|
| `NEED NI WAKS_rgb` | `.jpg` | 443 | Same 720×960 JPEGs already confirmed in the raw-blob audit. |
| `NEED NI WAKS_depth` | `.png`, **16-bit grayscale** (`color_type=0`, `bit_depth=16`) | 443 | **Different container than the raw `Data.depth` blob** (which is 8-bit RGBA) — see §6, this is the single most important finding of this session. |
| `NEED NI WAKS_confidence` | `.png`, 8-bit grayscale | 443 | Values `{50, 100}` only — matches the prior session's zlib-decompressed `depth_confidence` finding exactly. |
| `NEED NI WAKS_calib` | `.yaml` (human-readable OpenCV format) | 443 | Real `camera_matrix` (K) and `local_transform` — see §6b. This is the calibration the prior audit could not safely decode from raw bytes. |

**Validation performed, not assumed:**

- Confirmed all four subfolders list **the exact same 443 ids** —
  RGB, depth, confidence, and calibration are already correctly
  associated 1:1 by construction (the tool's own export, not something
  this session had to infer or match by timestamp).
- **21 node ids have no exported image at all**: the same 20 ids
  already found missing from `Admin.opt_ids` in the prior session
  (`67, 78, 132, 136, 187, 188, 196, 202, 219, 239, 244, 284, 328, 335,
  337, 340, 367, 368, 369, 370`), **plus node `464`** (the very last
  node in the sequence). Node 464's raw `Data.image`/`Data.depth` blobs
  were independently confirmed present and valid in the original
  audit — so this is the export tool's own behavior (for reasons not
  investigated — possibly an end-of-sequence edge case in whatever
  internal iteration it uses), not a sign of corruption in the source
  file. Reported as-is, not explained away.
- Re-decoded a spread of the exported RGB JPEGs — same 720×960
  dimensions as before, no regressions.

## 5. Stage C — Pose export

Two commands run, to compare the optimized graph against raw odometry
directly (not assumed to differ):

```
rtabmap-export.exe --poses --poses_camera --poses_gt --opt 2 --output_dir "...\poses_opt2" "...\NEED NI WAKS.db"
rtabmap-export.exe --poses --poses_camera --poses_gt --opt 3 --output_dir "...\poses_opt3" "...\NEED NI WAKS.db"
```

Actual stdout:

```
--opt 2: Loading optimized poses from database... done (444 optimized poses loaded).
         444 poses exported. (min=[0.433183,0.313126,-0.472153] max=[4.251524,5.801600,1.535149])
         0 scan poses exported to "..._gt_poses.txt".
--opt 3: Loaded 443 odometry poses from database.
         443 poses exported. (min=[-1.836371,-2.897331,-0.885509] max=[3.454149,4.989863,1.122591])
         0 scan poses exported to "..._gt_poses.txt".
```

**This directly answers the review's Stage C question**: `--opt 2`
printed, verbatim, that it is *"Loading optimized poses from
database"* — **confirmed, from the tool's own log output, not just its
help text, that it reuses `Admin.opt_poses`/`opt_ids` rather than
re-running global optimization.** The **444** count matches exactly
the 444-id optimized set the prior session already found by manually
decompressing `Admin.opt_ids`/`opt_poses` — independent cross-validation
between the two sessions' methods.

- `--poses_gt` produced a **completely empty** `..._gt_poses.txt` (0
  bytes, not even a header) for both runs — matching, and now
  confirmed by the official tool itself rather than by this project's
  own byte decoding, the prior finding that `Node.ground_truth_pose` is
  stored but contains no real data. The tool did not fabricate
  anything in its place.
- Pose file format (`--poses_format` default, 11):
  `timestamp x y z qx qy qz qw id`. Spot-checked: node 1's timestamp
  (`1796117123.029217`) and node 464's (`1796117768.075899`) match the
  raw `Node.stamp` values the prior session decoded directly from the
  database — same clock, same values, cross-validated again.
- The optimized (`--opt 2`) and raw-odometry (`--opt 3`) bounding boxes
  differ meaningfully (e.g. optimized min-Y `0.31` vs odometry min-Y
  `-2.90`) — expected, since optimization corrects for the odometry
  drift the prior session's audit flagged across the ~3-minute
  tracking-loss gap (`map_id` 0→1 split). **Not** interpreted here as
  evidence of correctness beyond "the optimizer changed the poses in a
  non-trivial way," which is all that can honestly be said without an
  independent physical reference.
- Per the review's explicit caution: **these poses are not assumed to
  be registered to any engineering-plan coordinate system.** They are
  RTAB-Map's own internal map frame, with origin and axis convention
  not otherwise verified.

## 6. Stage D — Geometry export

Command run:

```
rtabmap-export.exe --cloud --mesh --texture --opt 2 --output_dir "scans\processed\need_ni_waks\mesh" "scans\original\NEED NI WAKS.db"
```

Real tool output (abridged): assembled **1,291,509** raw points from
the depth images, voxel-filtered (0.01 m) to **943,342** points, wrote
`NEED NI WAKS_cloud.ply`; Poisson mesh reconstruction (depth=9, with
non-fatal "vertex pair not in list" warnings typical of real-world
Poisson reconstruction on a single-pass, non-watertight scan) produced
**268,668** polygons, textured and merged to one atlas, saved as
`NEED NI WAKS_mesh.obj` + `.mtl` + `.jpg` (149,961 vertices reported by
the exporter at save time).

**Validated by loading both files in Open3D** (format/structural
validity only — explicitly not a physical-accuracy claim):

| | Cloud (`.ply`) | Mesh (`.obj`) |
|---|---|---|
| Points / vertices | 943,342 | 127,159 (Open3D's own reader count; differs from the exporter's reported 149,961 — not investigated further, noted as a discrepancy) |
| Triangles | — | 163,551 |
| Has color | yes | 2 textures |
| Bounding box | `[-3.02,-1.44,-1.66]` to `[4.99,6.56,2.72]` (extent ≈ 8.0 × 8.0 × 4.4) | `[0.05,0.01,-0.85]` to `[4.96,6.40,1.75]` |
| Watertight | — | No (expected for a single walkthrough scan with occlusions; not treated as an error) |

The bounding-box extent (~8 m × 8 m, ~4.4 m tall) is **structurally
plausible for a building interior** and is now consistent, for the
first time, with the per-frame depth-value ranges found in §6a below —
previously (prior session) the raw-blob depth decode attempts produced
internally-inconsistent numbers that did not support any such
comparison.

## 6a. Depth — now resolved by the official decoder

This is the key unresolved question from `docs/db_audit_need_ni_waks.md`
§3.1/§12.2. The exported `NEED NI WAKS_depth/*.png` files are **16-bit
single-channel grayscale PNGs** (`color_type=0`, `bit_depth=16`) —
**a structurally different container than the raw `Data.depth` blob**
(8-bit RGBA), confirming the official library performs a real decode
(not a pass-through) when producing this output.

Decoded (Open3D) across five frames spread through the sequence,
treating pixel values as **millimetres** (RTAB-Map/ROS's standard 16UC1
depth convention — stated here as the applicable standard convention
for this pixel format, not an assumption invented for this file):

| `Data.id` | min (mm) | max (mm) | mean (mm) |
|---|---|---|---|
| 1 | 717 | 1,607 | 1,083.6 |
| 50 | 375 | 905 | 579.8 |
| 232 | 621 | 1,910 | 1,117.7 |
| 400 | 492 | 919 | 674.9 |
| 463 | 1,192 | 3,810 | 2,116.5 |

**Every value across all five sampled frames is physically plausible
for an indoor scan (0.37 m – 3.81 m)** — a complete reversal from the
prior session's manual decode attempts, which produced internally
inconsistent results (frames with identical statistics despite
different byte content, and values clustered at suspicious powers of
two). This is strong, if still not independently ground-truthed,
evidence that the official decoder is reading real, sane depth, and
that this project's own manual byte-level reverse-engineering attempt
(correctly) failed rather than silently producing wrong numbers.

Cross-checked against `depth_confidence` (frame 1): confidence=50
pixels ranged 717–1,560 mm (mean 1,157), confidence=100 pixels ranged
735–1,607 mm (mean 1,083) — no dramatic separation, consistent with the
prior session's finding that confidence level doesn't obviously flag a
distinct invalid/sentinel band in this file.

**Still not independently verified**: no physical ground-truth distance
exists to confirm these millimetre values are correct in an absolute
sense (only that they are now self-consistent and plausible, which is
a meaningfully stronger position than before). `Mem/DepthCompressionFormat`
in the database's own saved parameters reads `.rvl` (see §6b) — yet the
depth container the official tool reads from is structurally an 8-bit
RGBA PNG and the decoder clearly produces sane 16-bit-mm output from
it, so whatever internal logic RTAB-Map uses to decide how to interpret
that blob was not reverse-engineered here; it was simply exercised, as
intended for this stage.

## 6b. Calibration — now resolved by the official decoder

The exported `NEED NI WAKS_calib/*.yaml` files are genuine OpenCV-format
YAML, e.g. (node 1):

```yaml
camera_name: "1"
image_width: 720
image_height: 960
camera_matrix:    # 3x3, row-major
  [671.732, 0, 362.966,  0, 671.732, 481.644,  0, 0, 1]
local_transform:  # 3x4, row-major
  [-1.19e-7, 0, 1.0, 0,   0, -1.0, 0, 0,   1.0, 0, -1.19e-7, 0]
```

- `camera_matrix` is a standard pinhole intrinsics matrix: `fx=fy≈671.7`
  (square pixels, no skew), `cx≈362.97`, `cy≈481.64` — close to, but not
  exactly, the geometric image center (360, 480), as expected for a
  real calibration rather than an assumed default.
- **`fx`/`fy`/`cx`/`cy` vary slightly frame to frame** (checked nodes 1,
  50, 232, 400, 463: `fx` ranged 670.9–680.0) — confirms the prior
  session's "possible autofocus/re-metering drift" hypothesis from raw
  byte probing, now with real numbers instead of an unverified pattern.
- `local_transform` is **exactly constant across every frame checked**
  and **is** a valid rotation matrix (no translation: all values in the
  4th column are 0) — resolving the prior session's failed attempt to
  manually locate and validate this field. This is the real
  camera-to-device-frame extrinsic.
- This fully supersedes `docs/db_audit_need_ni_waks.md` §4's cautious
  "calibration partially and cautiously reverse-engineered" conclusion
  for width/height/intrinsics/extrinsics: **all four are now known,
  from the official decoder, not guessed.**

## 7. Stage E — Alignment audit

Checked directly (id-set arithmetic across the actual exported files,
not assumed):

- **RGB, depth, confidence, and calibration exports share exactly the
  same 443 node ids** — already associated correctly by the export
  tool itself.
- **The optimized pose set (`--opt 2`, 444 ids) and the image set (443
  ids) overlap almost completely**: every imaged id has an optimized
  pose; the only pose without a matching image is node **464** (§4).
  **443 of 464 total nodes have a matching RGB frame, depth frame,
  confidence map, calibration record, *and* optimized pose
  simultaneously** — this is the usable set for any future
  pixel-to-3D work, not all 464.
- The 20 ids absent from both the image export and the optimized pose
  set are exactly the same 20 ids found missing from `Admin.opt_ids` in
  the prior session — consistent, not a new/different gap.
- **What's now available for a future (not-yet-implemented) projection
  step**: per usable node — a real RGB frame, a real depth frame now in
  verified-plausible millimetres, a real per-frame camera intrinsics
  matrix, a real constant camera-to-device extrinsic, and a real
  optimized 6-DoF pose in RTAB-Map's own map frame. **No pixel-to-3D
  mapping was implemented this session** — only confirmed that every
  piece it would need now exists and is correctly associated, per the
  explicit instruction to stop short of that.
- **Not assumed**: that this map frame aligns with any engineering-plan
  coordinate system. Nothing checked this session establishes that; it
  was not in scope here and no reference exists in this file to check
  it against (no real `ground_truth_pose`, per §5).

## 8. Reproducibility summary

| Item | Value |
|---|---|
| RTAB-Map version used | `0.24.2` (exact match to `Admin.version`) |
| Source database SHA-256 (original, re-verified) | `0CDCC9BB903D975DA1E0B098422CE9E88D9D31D1D6A760C7FFDBBFB8A8B86ECF` |
| Working-copy path | `scans/original/NEED NI WAKS.db` (now set read-only on disk) |
| Output root | `scans/processed/need_ni_waks/` (git-ignored, confirmed) |
| Total output | 1,782 files, ~145 MB |
| Commands executed | `rtabmap-info.exe "<db>"`; `rtabmap-export.exe` (no args, for `--help`); `rtabmap-export.exe --version`; `rtabmap-export.exe --images_id --output_dir ".../images" "<db>"`; `rtabmap-export.exe --poses --poses_camera --poses_gt --opt 2 --output_dir ".../poses_opt2" "<db>"`; `rtabmap-export.exe --poses --poses_camera --poses_gt --opt 3 --output_dir ".../poses_opt3" "<db>"`; `rtabmap-export.exe --cloud --mesh --texture --opt 2 --output_dir ".../mesh" "<db>"` |
| RGB/depth/confidence/calib frames exported | 443 of 464 (ids listed in §4) |
| Optimized poses exported (`--opt 2`) | 444 of 464 |
| Raw odometry poses exported (`--opt 3`) | 443 of 464 |
| Ground-truth poses exported | 0 (confirmed empty, not fabricated) |
| Assembled cloud | 943,342 points (post voxel-filter) |
| Mesh | 268,668 polygons / 163,551 triangles (Open3D), textured |

## 9. Unverified assumptions and blockers — explicit

- **Depth values are now plausible in millimetres, but not
  independently ground-truthed.** No physical reference measurement
  exists in this file or on hand to confirm absolute correctness.
- **Pose-graph coordinate frame is not verified against any
  engineering-plan or real-world coordinate system.** Only internal
  self-consistency (§5, §7) was checked.
- **The `Mem/DepthCompressionFormat=".rvl"` parameter vs. the actual
  8-bit-RGBA `Data.depth` container shape remains an open, unresolved
  discrepancy** — not investigated further this session (would require
  reading RTAB-Map's actual depth-decoding source path, out of scope
  for "use the official tool, don't reverse-engineer the format
  ourselves").
- **Node 464's missing image/odometry-pose export** and **the
  127,159-vs-149,961 mesh vertex count discrepancy** are both noted,
  not explained — neither was investigated further.
- **The 20-node gap in the optimized pose/image sets** is unchanged
  from the prior session and still not explained.
- No pixel-to-3D projection exists anywhere in this project. This
  report only confirms the inputs for it are now available and
  correctly associated for 443 of 464 nodes.

## 10. Impact on existing work

No file under `backend/`, `website/`, or any existing test was read,
modified, or depended upon. Nothing from `scans/processed/need_ni_waks/`
was committed or referenced by any committed code. This is purely new,
git-ignored, local extraction output plus this report document.
