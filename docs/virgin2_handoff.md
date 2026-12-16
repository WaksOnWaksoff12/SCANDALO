# SCANDALO — Virgin 2 Handoff

Read alongside `CLAUDE.md` (master project instructions) and
`docs/virgin1_handoff.md` (Virgin 1). This document covers only what
those two do not already state: Virgin 2's scope, what was built and
decided, and what is left.

## 1. Completed milestone

**Virgin 2 — Point-Cloud Preprocessing: complete, in five stages.**

| Stage | Scope |
|---|---|
| 2A | Mesh-to-point-cloud sampling (uniform / Poisson-disk) |
| 2B | Voxel downsampling |
| 2C | Statistical outlier removal |
| 2D | Preprocessing quality reporting (JSON) |
| 2E | Safe output saving + a dedicated preprocessing CLI |

This is a narrower slice of CLAUDE.md's "Phase 2 — Advanced geometry
processing" than the full phase: plane detection, wall/floor
identification, and surface extraction are **not** part of Virgin 2 — see
§11 for the proposed Virgin 3 scope. Virgin 2 also does not touch the AI
layer, the ruler, or the website; those remain out of scope per
CLAUDE.md's roadmap.

Each stage was implemented, tested, and committed as its own checkpoint,
then the full suite was re-run before moving to the next stage, matching
how Virgin 1 was run.

## 2. New modules and their responsibilities

All under `backend/geometry/` and `backend/`, alongside Virgin 1's
modules (which were not modified):

| Module | Responsibility |
|---|---|
| `point_cloud_sampler.py` | `sample_mesh_to_point_cloud(mesh, number_of_points, method="uniform"\|"poisson_disk", use_triangle_normal=False, poisson_init_factor=5.0)` → `SamplingResult`. Samples a mesh's surface into a point cloud via Open3D's own samplers. Never mutates the input mesh. Reports, per call, whether vertex colors/normals actually carried over, and whether a UV-mapped texture's color did (it never does — see §7). |
| `point_cloud_downsampler.py` | `downsample_point_cloud(cloud, voxel_size)` → `DownsampleResult`. Wraps `voxel_down_sample`. Validates `voxel_size` itself (positive, finite) because Open3D's own function silently accepts NaN/inf. Reports point counts and bounding boxes before/after, and whether colors/normals survived. |
| `outlier_removal.py` | `remove_statistical_outliers(cloud, nb_neighbors, std_ratio, over_cleaning_warning_fraction=0.3)` → `OutlierRemovalResult`. Wraps `remove_statistical_outlier`. Returns the kept cloud **and** a `removed_point_cloud` **and** `removed_indices` (Open3D itself only returns what was kept) — see §8 on auditability. Warns, never blocks, on settings that look like over-cleaning. |
| `preprocessing_report.py` | `record_stage(operation, parameters, geometry_before, geometry_after, attribute_notes, warnings)` → `StageRecord`; `new_preprocessing_report(source_path)` → `PreprocessingReport` (pre-populated with the project's standing cautionary notes); `write_preprocessing_report(report, destination, source_scan_path, overwrite=False)`. Builds and writes the grouped JSON quality report. Takes geometry objects directly, so it has no import dependency on the other Stage 2 modules. |
| `point_cloud_writer.py` | `save_processed_point_cloud(cloud, destination, source_scan_path, overwrite=False, write_ascii=False)`; `is_inside_original_scans_dir(path)`. Writes a processed cloud as PLY. Refuses to overwrite the original scan file, refuses a destination that resolves to an existing file without `overwrite=True`, and refuses outright any destination under a `scans/original/`-shaped path, regardless of overwrite — see §8. |
| `cli_preprocess.py` | New CLI, separate from `cli_inspect.py`: `python backend/cli_preprocess.py <scan_path> [--sample-points N [--sample-method ...]] [--voxel-size SIZE] [--nb-neighbors N --std-ratio RATIO] [--output PATH [--overwrite-output]] [--save-removed-outliers PATH] [--report PATH [--overwrite-report]]`. Chains sample → downsample → outlier-removal, each stage optional. See §5 for the actual command run against the real scan. |

Tests mirror this 1:1 in `backend/tests/`: `test_point_cloud_sampler.py`,
`test_point_cloud_downsampler.py`, `test_outlier_removal.py`,
`test_preprocessing_report.py`, `test_point_cloud_writer.py`,
`test_cli_preprocess.py`. Same conventions as Virgin 1: stdlib
`unittest` only, synthetic data for all exact-value assertions, one
`@unittest.skipUnless`-guarded real-scan integration test per module (two
for the CLI).

`backend/main.py` is still empty. `backend/ai/`, `backend/measurements/`,
and `website/` are still empty placeholders for later phases.

## 3. Current repository structure

```
SCANDALO/
├── .venv/ or .venv312/        (not committed; name differs per machine)
├── backend/
│   ├── main.py                       empty — not yet an entry point
│   ├── cli_inspect.py                Virgin 1 CLI: load -> inspect -> report -> visualize
│   ├── cli_preprocess.py             Virgin 2 CLI: sample -> downsample -> remove outliers -> save/report
│   ├── test_open3d.py                original Phase-0 smoke test (untouched)
│   ├── ai/                           empty — Phase 3
│   ├── geometry/
│   │   ├── __init__.py
│   │   ├── scan_loader.py            Virgin 1
│   │   ├── scan_inspector.py         Virgin 1
│   │   ├── report.py                 Virgin 1
│   │   ├── point_cloud_sampler.py    Virgin 2, Stage 2A
│   │   ├── point_cloud_downsampler.py Virgin 2, Stage 2B
│   │   ├── outlier_removal.py        Virgin 2, Stage 2C
│   │   ├── preprocessing_report.py   Virgin 2, Stage 2D
│   │   └── point_cloud_writer.py     Virgin 2, Stage 2E
│   ├── measurements/                 empty — Phase 4
│   └── tests/
│       ├── __init__.py
│       ├── test_scan_loader.py               Virgin 1
│       ├── test_scan_inspector.py             Virgin 1
│       ├── test_report.py                     Virgin 1
│       ├── test_cli_inspect.py                Virgin 1
│       ├── test_point_cloud_sampler.py        Virgin 2
│       ├── test_point_cloud_downsampler.py    Virgin 2
│       ├── test_outlier_removal.py            Virgin 2
│       ├── test_preprocessing_report.py       Virgin 2
│       ├── test_point_cloud_writer.py         Virgin 2
│       └── test_cli_preprocess.py             Virgin 2
├── datasets/                   empty placeholder
├── docs/
│   ├── virgin1_handoff.md
│   └── virgin2_handoff.md      this file
├── scans/
│   ├── original/                .gitkeep tracked; real scan files git-ignored
│   │   └── JOHN RICK BARRACKS.{obj,mtl,jpg}   (local only, not in git)
│   └── processed/                .gitkeep tracked; generated output git-ignored
│       ├── barracks_inspection.json            (Virgin 1, local only)
│       ├── barracks_cloud.ply                   (Virgin 2, local only — see §5)
│       └── barracks_preprocessing_report.json   (Virgin 2, local only — see §5)
├── website/                     empty placeholder — Phase 5
├── requirements.txt             open3d==0.20.0, numpy==2.5.5
├── requirements-gtx-snapshot.txt
├── .gitignore
├── README.md
└── CLAUDE.md
```

`scans/processed/`'s new Virgin 2 files are confirmed git-ignored
(`git status --ignored` lists them under "Ignored files", same pattern
as Virgin 1's `barracks_inspection.json`) — no change to `.gitignore` was
needed.

## 4. Python and Open3D versions

| Item | Value |
|---|---|
| Python | 3.12.10 |
| Open3D | 0.20.0 |
| NumPy | 2.5.5 |
| Virtual environment | `.venv312` (used throughout this session) |
| GPU | CPU-only Open3D build assumed everywhere in `backend/`, unchanged from Virgin 1. No GPU-dependent code was added. |

No new dependencies were installed for Virgin 2 — every new module uses
only Open3D, NumPy, and the Python standard library (`json`, `pathlib`,
`dataclasses`, `argparse`, `subprocess` in tests).

## 5. Latest automated test results

```powershell
.venv312\Scripts\python.exe -m unittest discover -s backend/tests -t backend -v
```
**173/173 passed**, re-run immediately before writing this handoff, with
the real scan present locally (0 skips). Breakdown:

| Suite | Tests |
|---|---|
| Virgin 1 (all four modules + CLI) | 51 |
| `test_point_cloud_sampler.py` (2A) | 27 |
| `test_point_cloud_downsampler.py` (2B) | 18 |
| `test_outlier_removal.py` (2C) | 20 |
| `test_preprocessing_report.py` (2D) | 16 |
| `test_point_cloud_writer.py` (2E) | 16 |
| `test_cli_preprocess.py` (2E) | 25 |
| **Total** | **173** |

## 6. Real-scan preprocessing run

Command actually run against the real export:

```powershell
.venv312\Scripts\python.exe backend\cli_preprocess.py "scans/original/JOHN RICK BARRACKS.obj" --sample-points 300000 --sample-method uniform --voxel-size 0.02 --nb-neighbors 16 --std-ratio 2.0 --output "scans/processed/barracks_cloud.ply" --report "scans/processed/barracks_preprocessing_report.json"
```

Recorded point counts (from the written JSON report):

| Stage | Point count before | Point count after |
|---|---|---|
| `sample_mesh_to_point_cloud (uniform)` | 97,451 (mesh vertices) | 300,000 |
| `downsample_point_cloud` (voxel_size=0.02) | 300,000 | 159,961 |
| `remove_statistical_outliers` (nb_neighbors=16, std_ratio=2.0) | 159,961 | **156,228 (final)** |

Outlier removal discarded 3,733 points (2.3% of its input) — under the
30% over-cleaning caution threshold, so no warning fired there. The
sampling stage's own warning (texture color not carried over) did fire,
as expected for this file (see §7).

Output files, both local-only (git-ignored, under `scans/processed/`):
- `barracks_cloud.ply` — 7,499,150 bytes (~7.2 MiB), the final 156,228-point cloud.
- `barracks_preprocessing_report.json` — 4,812 bytes, the full 3-stage report.

The original `JOHN RICK BARRACKS.obj`/`.mtl`/`.jpg` files were SHA-256
hash-verified byte-identical before and after this run.

The point cloud was then visually inspected by the user via:
```powershell
.venv312\Scripts\python.exe backend\cli_inspect.py "scans/processed/barracks_cloud.ply" --visualize
```
(`cli_inspect.py`'s existing `--visualize` flag already supports any
loadable point-cloud PLY — no new visualization code was written for
Virgin 2.)

## 7. The "rainbow" coloring the user saw — verified, not assumed

**The coloring is not applied by SCANDALO. It is Open3D's legacy
visualizer's own default behavior for an uncolored point cloud.** This
was verified, not assumed, by:

1. **Code search**: no module in `backend/` (Virgin 1 or Virgin 2) calls
   `paint_uniform_color`, sets `PointColorOption`, or otherwise assigns
   display color anywhere in the path that produced or viewed
   `barracks_cloud.ply`. `cli_inspect.py`'s `--visualize` call is a plain
   `o3d.visualization.draw_geometries([display_geometry], ...)` with no
   color override.
2. **Confirming the cloud itself has no colors**: the Stage 2A/2B report
   for this exact run shows `colors_carried_over: false` at every
   stage — `barracks_cloud.ply` has zero per-point color data (expected:
   the real scan has a UV-mapped texture, not vertex colors, and texture
   color never survives sampling — see `point_cloud_sampler.py`'s own
   module docstring, and item 1 of §8 below).
3. **Direct inspection of Open3D's render state**: creating a
   `Visualizer`, adding this exact (uncolored) cloud, and reading
   `get_render_option().point_color_option` back returns
   `PointColorOption.Default` — the option Open3D itself falls back to
   when no explicit color source is set.
4. **A controlled synthetic test**: built a point cloud with **no**
   colors and a smoothly increasing Z/depth value, rendered it offscreen,
   and sampled rendered pixel colors. The rendered colors varied smoothly
   through a blue → cyan → yellow progression as the underlying
   depth/height value changed — the signature of a Jet-style rainbow
   colormap, not a flat or single-hue render. This confirms Open3D's
   `Default` option, with no per-point color present, substitutes a
   height/depth-keyed rainbow colormap rather than (for example) a flat
   gray.

So: the rainbow appearance is Open3D's own fallback visualization for
colorless geometry, triggered here because `barracks_cloud.ply` has no
color data at all (per §8's texture-color limitation) — it carries no
information from SCANDALO about elevation, classification, or anything
else. It should not be read as a meaningful data channel.

## 8. Known limitations

1. **Texture-derived RGB never survives sampling.** Open3D's mesh point
   samplers only carry per-vertex colors (`mesh.vertex_colors`) onto
   sampled points; they do not project UV coordinates onto a texture
   image. The real JOHN RICK BARRACKS export has a UV-mapped texture and
   **no vertex colors**, so every point cloud Virgin 2 produces from it
   is colorless. This is flagged by an explicit warning on every
   sampling run, not silently dropped — but it remains a real capability
   gap: there is currently no way to get the photographic texture's
   color onto a point cloud derived from this scan. Projecting sampled
   points' barycentric UVs onto the texture image would need its own
   dedicated implementation.
2. **Coordinate units remain unverified.** Every Virgin 2 module and
   report carries the same "unverified units" note as Virgin 1
   (CLAUDE.md §8). `voxel_size`, bounding boxes, and point counts are
   never labeled meters or centimeters anywhere in the code, CLI output,
   or JSON report — including in this document (§6's `voxel_size=0.02`
   is reported exactly as given, with no unit attached).
3. **Downsampling and outlier removal can discard small real detail, not
   just noise.** Voxel downsampling collapses everything inside a voxel
   to one representative point — a voxel_size chosen for the bulk of a
   structure can be too coarse for thin features (door trim, narrow
   edges). Statistical outlier removal is parameter-sensitive: too
   aggressive a `std_ratio`/`nb_neighbors` setting can strip legitimate
   sparse structural points (a thin edge, a far corner) along with actual
   sensor noise, not distinguish between the two. Both modules warn on
   settings that look aggressive, but neither can tell "real but sparse"
   from "noise" on its own — that judgment stays with whoever picks the
   parameters.
4. **A reporting metric bug found while writing this handoff:**
   `PreprocessingReport.to_dict()`'s `summary.total_points_removed_across_stages`
   sums `(point_count_before - point_count_after)` across every stage
   indiscriminately. For a pipeline that starts with mesh sampling (which
   *increases* the point count, since "before" is the mesh's vertex
   count, not a point count being thinned), this produces a nonsensical
   negative total — confirmed in the actual `barracks_preprocessing_report.json`
   from §6: `"total_points_removed_across_stages": -58777` (a sampling
   gain of +202,549 netted against a downsampling loss of -140,039 and
   an outlier-removal loss of -3,733). The per-stage counts themselves
   are correct; only this one aggregate summary field is misleading. Not
   fixed in this handoff pass (documentation only, per this task's
   scope) — flagged here for a small, explicit fix before Virgin 3 adds
   more stages to the same report.
5. **No ground truth for "correct" preprocessing on the real scan.**
   Synthetic-data tests have exact expected values; real-scan tests only
   check structural properties (counts move in the right direction,
   bounds stay sane, warnings fire when expected) — never "is 156,228
   the right number of points," which has no independently verified
   answer.
6. **`--save-removed-outliers` failures are currently non-fatal** (a CLI
   `Note:` to stderr, not an error, and exit code stays `0`). Flagged as
   a pending follow-up item by the project owner; not changed in this
   handoff (see "Open follow-ups" below).
7. All Virgin 1 limitations (vertex-count discrepancy, legacy-visualizer
   texture-slot quirk, Filament renderer unusable on the Aspire's MX330)
   remain unchanged and unrelated to Virgin 2's own code.

### Open follow-ups (explicitly deferred, not implemented)
- Make `--save-removed-outliers` exit non-zero on a write failure when
  the user explicitly requested that file.
- Fix `total_points_removed_across_stages` (item 4 above) — most likely
  by excluding a sampling stage from that running total, or by reframing
  it as "net change" rather than "removed."

## 9. Important design decisions

- **Fixed, non-configurable stage order**: sample → downsample → remove
  outliers. `cli_preprocess.py` does not expose a way to reorder these;
  changing the order changes results (e.g. downsampling before outlier
  removal changes which points even exist to be flagged as outliers), so
  reordering would need its own explicit discussion, not a quiet default
  choice.
- **Removed points are always auditable, never silently discarded.**
  `remove_statistical_outliers()` returns `removed_indices` (into the
  original cloud) and a `removed_point_cloud` alongside the kept result —
  Open3D's own API only returns what was kept. The CLI exposes this via
  `--save-removed-outliers`.
- **Output-file safety mirrors and extends Virgin 1's report-writing
  pattern.** `point_cloud_writer.py` and `preprocessing_report.py` both:
  refuse to overwrite an existing destination without an explicit
  `overwrite=True`; refuse to let a destination resolve to the original
  scan file; and (new in Virgin 2) refuse outright any destination whose
  path looks like `scans/original/...`, regardless of the overwrite flag —
  processed output has no legitimate reason to ever land there.
- **No import coupling between Stage 2D's reporting and Stages
  2A–2C's result types.** `record_stage()` takes plain Open3D geometry
  objects, not a `SamplingResult`/`DownsampleResult`/`OutlierRemovalResult`.
  This keeps the reporting module independently testable and reusable,
  at the cost of the orchestrating CLI code having to read each stage's
  own result fields into `record_stage()`'s generic parameters itself.
- **Virgin 1 files were not imported from or modified.** Where Virgin 2
  needed logic similar to Virgin 1's (e.g. the texture-placeholder check
  in `scan_inspector.py`, or `report.py`'s overwrite-safety checks), it
  is reimplemented locally in the new module rather than imported, so
  Virgin 1 stays exactly as handed off and Virgin 2 has no hidden
  dependency on it changing in lockstep.
- **No new dependency was added**; every new capability (sampling,
  downsampling, outlier removal) is a thin, validated wrapper around an
  Open3D 0.20.0 method that already ships in `requirements.txt`.

## 10. Git status

```
66511ba  Virgin 2 Stage 2E: Safe saving and preprocessing CLI
```
On branch `main`. Pushed to `origin/main` — confirmed via `git fetch` +
`git rev-parse` that local `main` and `origin/main` are both exactly
`66511ba` (clean fast-forward push `e812854..66511ba`, no force, no
conflicts). `git status` reports a clean working tree; the only
untracked-but-ignored files are the real scan and the Virgin 1/Virgin 2
generated outputs under `scans/`, all correctly excluded by the existing
`.gitignore` (no `.gitignore` change was needed).

Commit history for this milestone:
```
66511ba Virgin 2 Stage 2E: Safe saving and preprocessing CLI
6cb7af9 Virgin 2 Stage 2D: Preprocessing quality reporting
45568ea Virgin 2 Stage 2C: Statistical outlier removal
ad7347c Virgin 2 Stage 2B: Voxel downsampling
cbc0014 Virgin 2 Stage 2A: Mesh-to-point-cloud sampling
e812854 Add scan directory placeholders
```

This handoff document itself is not yet committed — written and saved
locally, pending the project owner's review and approval per this task's
instructions.

## 11. Proposed Virgin 3 scope

Per CLAUDE.md's roadmap, the next reasonable slice of "Phase 2 —
Advanced geometry processing" is **geometric plane detection and
wall/floor candidate identification** — narrower than the full phase,
consistent with how Virgin 1 and Virgin 2 were each scoped:

- RANSAC-based (or Open3D's built-in `segment_plane`) planar segmentation
  of the processed point cloud from Virgin 2.
- Basic classification of detected planes into rough candidate roles
  (e.g. "horizontal, low Z → floor candidate"; "vertical → wall
  candidate") using simple geometric heuristics (plane normal
  orientation, extent, position) — **not** AI-based recognition yet
  (that is Phase 3 in CLAUDE.md, still out of scope).
- Reporting each detected plane's geometry (normal, inlier count, extent,
  centroid) with the same "estimated, not validated" framing Virgin 1
  and 2 use for every other number.
- Explicitly **not** claiming these are measurement-grade wall/floor
  dimensions — a detected plane is a candidate structural surface, not a
  verified physical wall. Any "width"/"height" number attached to a
  detected plane would need the same disclaimers `scan_inspector.py`
  already attaches to a bounding box (CLAUDE.md §8): a geometric extent
  is not automatically a validated physical dimension.

As with Virgin 2, this would need its own staged breakdown (e.g. plane
segmentation first, then candidate classification, then reporting)
rather than one block, and explicit project-owner approval before any
implementation begins. **Virgin 3 has not been started.**
