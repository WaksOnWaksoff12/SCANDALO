# Minimal RTAB-Map Extraction Plan — "NEED NI WAKS.db"

**Status: plan only. Nothing in this document has been executed.** It
follows directly from `docs/db_audit_need_ni_waks.md` (especially §9
and the new §12), written for the project owner's review before any
step runs. Every step below is gated — stop and report back before
moving to the next one.

## 1. Goal and why this approach

Extract, from the recovered RTAB-Map database, exactly three things:
RGB frames, the already-optimized mesh/point cloud, and camera poses —
**using RTAB-Map's own official tooling, version-matched to the file's
own `Admin.version` (`0.24.2`)**, instead of any custom binary decoding.

This is a direct conclusion from the audit, not a default preference:

- §3.1/§12.2 of the audit found the depth-image byte encoding
  **unresolved** after a genuine, source-informed decoding attempt —
  continuing to guess byte layouts would risk exactly the "invented
  depth scale" outcome this project's rules forbid.
- §4 found the calibration blob's intrinsics/extrinsics **not safely
  decodable** from first principles either.
- §12.3 found that RTAB-Map's own optimizer **already** produced a
  single, internally-consistent pose set spanning both `map_id`
  segments (`Admin.opt_poses`/`opt_ids`), and §12.4 found that
  `rtabmap-export`'s `--opt 2` flag can reuse that directly.

In short: the same software version that wrote this file already knows
how to read it correctly. Re-deriving any of that ourselves would be
redundant at best and a source of invented numbers at worst.

## 2. What this plan does NOT do

- Does not decode `Data.image`/`Data.depth`/`Data.calibration` blobs by
  hand for any purpose beyond what the audit already did (read-only
  structural inspection).
- Does not modify the existing `backend/geometry` or
  `backend/measurements` engines.
- Does not extract the full dataset for training, and does not start
  Virgin 9 (structural recognition/YOLO) in any form.
- Does not claim physical/metric accuracy at any step — every gate
  below checks *file validity and internal consistency* only, never
  real-world correctness.
- Does not push, merge, or commit the database, extracted frames, or
  any generated cloud/mesh/texture file.
- Does not upload any extracted content (frame, cloud, mesh, texture)
  to any external service.

## 3. Required tooling (not yet installed on this machine)

- **RTAB-Map 0.24.2 Desktop**, official Windows build, from
  [github.com/introlab/rtabmap/releases](https://github.com/introlab/rtabmap/releases)
  (confirmed this session to be a real, published release with Windows
  binaries — see audit §12.1). Matching the exact version that wrote
  the file avoids any "open with an incompatible/older build" risk.
- The Windows release bundles a GUI database viewer; whether the
  command-line tools (`rtabmap-export` and friends) ship in the same
  install or need a separate download **was not confirmed this
  session** — check the release's asset list once approved to proceed,
  rather than assuming.
- This is a new desktop application install, not a Python package —
  flagged for explicit approval the same way `CLAUDE.md` already
  requires for new pip dependencies ("Do not install additional
  packages without explaining why and obtaining approval").

## 4. Step-by-step plan with verification gates

**Gate 0 (before Step 1): project-owner approval to install RTAB-Map
0.24.2 Desktop on this machine.** Nothing below runs without it.

### Step 1 — Install and verify the tool itself

1. Download and install the official RTAB-Map 0.24.2 Windows release.
2. Confirm the installed app reports its own version as `0.24.2` (or
   another version it states is compatible) — not assumed.
3. Open the **working copy** (`scans/original/NEED NI WAKS.db` — never
   the original Downloads file) in RTAB-Map's Database Viewer, using
   whatever read-only/no-modify mode the viewer offers, if any.

**Gate 1 — stop and report:**
- Does the viewer open the file without error or "upgrade database?"
  prompt? (If it prompts to upgrade/modify the file, **stop and do not
  accept** — that would alter file state, which contradicts "never
  modify original scan data." Report back instead.)
- Does the viewer's own summary (node count, link count, etc.) match
  the counts this audit already independently confirmed (464 nodes,
  1,445 links, 464 Data rows)? Any mismatch gets investigated before
  continuing, not waved through.

### Step 2 — Pose export only (smallest, lowest-risk extraction first)

Proposed command (to confirm/adjust once the tool is actually
installed and `--help` can be read directly, per the audit's own
caveat that the full flag list was read from source, not run):

```
rtabmap-export --poses --poses_camera --poses_gt --opt 2 ^
  "scans\original\NEED NI WAKS.db" ^
  --output_dir "scans\processed\need_ni_waks_extraction\poses"
```

`--opt 2` explicitly reuses the optimized poses already computed and
stored in the database (`Admin.opt_poses`/`opt_ids`, confirmed present
and spanning both map segments in audit §12.3) instead of re-running
global optimization ourselves.

**Gate 2 — stop and report, before Step 3:**
- Pose count sane (≤464, consistent with the 444-id optimized set the
  audit already found, or with whatever `--opt 2` actually yields)?
- Values finite, non-degenerate, and in the same general trajectory
  shape as the raw `Node.pose` values this audit already decoded
  independently (not expected to be identical — `--opt 2` poses are
  the *optimized* graph result, raw `Node.pose` is per-node odometry —
  but a wildly different trajectory shape would be a red flag worth
  stopping on)?
- Ground-truth pose export, if attempted, comes back empty/trivial —
  consistent with audit §5's finding that `ground_truth_pose` is
  stored as all-zero, not silently fabricated as something else by the
  tool.
- Output confirmed to land only in a new, local, `.gitignore`-covered
  path (verify with `git check-ignore -v` before anything else touches
  it, the same way the original `.db` copy was confirmed in §1 of the
  audit).

### Step 3 — RGB image extraction (real photographic content — higher care)

```
rtabmap-export --images ^
  "scans\original\NEED NI WAKS.db" ^
  --output_dir "scans\processed\need_ni_waks_extraction\images"
```

**Gate 3 — stop and report, before Step 4:**
- Image count and dimensions match what the audit already
  independently verified from the raw blobs (464 images, 720×960)?
- Confirmed the output folder is git-ignored before anything else
  touches it.
- Confirmed, again, that nothing here is uploaded anywhere. These are
  real photographs of a physical space — the project owner decides
  whether/how they get looked at or used further; this plan does not
  presume that decision.

### Step 4 — Optimized mesh/cloud export

```
rtabmap-export --cloud --mesh --texture --opt 2 ^
  "scans\original\NEED NI WAKS.db" ^
  --output_dir "scans\processed\need_ni_waks_extraction\mesh"
```

Again using `--opt 2` to reuse RTAB-Map's own already-computed,
cross-map-segment-spanning optimization (audit §12.3) rather than
re-deriving it.

**Gate 4 — stop and report:**
- Load the resulting `.ply`/`.obj` in Open3D (already an approved
  project dependency) purely to confirm it parses as a structurally
  valid, non-empty mesh/cloud (vertex count > 0, face count > 0, finite
  bounding box). **This is a file-format validity check only — not a
  claim that the geometry is physically accurate**, per §7 of the
  audit and this project's standing rule against conflating "the
  reconstruction is internally consistent" with "the reconstruction is
  metrically correct."
- Confirm output stays local and git-ignored.

### Step 5 — not part of this plan

Deciding whether/how any extracted output (poses, images, mesh) feeds
into the existing backend pipeline (Open3D processing, dataset
manifest, comparison engine, etc.) is a separate design discussion for
after Steps 1–4 are reviewed and approved individually. Not started
here. Virgin 9 remains untouched regardless of this plan's outcome.

## 5. Blockers / what's needed from the project owner before Step 1

1. **Approval to install RTAB-Map 0.24.2 Desktop** (official GitHub
   binary) on this machine — a new desktop application, not a pip
   package, but the same "explain and get approval first" principle
   applies.
2. **Confirmation of where extracted output should live** — this plan
   proposes a new, git-ignored subfolder under `scans/processed/`
   (consistent with the existing `.gitignore` pattern for that
   directory), but the project owner may prefer a location fully
   outside the repository instead.
3. **Confirmation of intent for the extracted RGB images** (Step 3)
   once they exist, given they are real photographs of a physical
   space — this plan extracts them for structural verification only
   (count/dimensions) and makes no further use of them.

## 6. Relationship to the existing feature-branch work

None of the above touches `backend/`, `website/`, or any existing
test — same boundary the audit itself stayed within. If/when Step 5 is
eventually scoped and approved, it would be a new, separate piece of
work on top of (not a modification of) the existing seven committed
checkpoints.
