# SCANDALO — Virgin 3 Handoff

Read alongside `CLAUDE.md` (master project instructions),
`docs/virgin1_handoff.md` (Virgin 1), and `docs/virgin2_handoff.md`
(Virgin 2). This document covers only what those three do not already
state: Virgin 3's scope, what was built and decided, the real-scan
findings, and what is left.

## 1. Completed milestone

**Virgin 3 — Geometric Surface Detection: complete, in five stages.**

| Stage | Scope |
|---|---|
| 3A | Validated single-plane RANSAC wrapper |
| 3B | Iterative multi-plane detector (explicit stopping rules, index provenance) |
| 3C | Plane geometry, RMS residuals, conservative candidate classification |
| 3D | Dedicated JSON reporting |
| 3E | Point-cloud-only CLI (visualization + safe export) |

This is the narrower slice of CLAUDE.md's "Phase 2 — Advanced geometry
processing" that Virgin 2's own handoff proposed: RANSAC-based plane
segmentation and rough wall/floor candidate classification. It does
**not** touch AI-based recognition (Phase 3), the enhanced ruler
(Phase 4), or the website (Phase 5) — all remain out of scope. Each
stage was implemented, tested, and committed as its own checkpoint,
with the full regression suite re-run before moving to the next stage,
matching how Virgin 1 and Virgin 2 were each run.

## 2. New modules and their responsibilities

All under `backend/geometry/` and `backend/`, alongside Virgin 1 and
Virgin 2's modules (none of which were modified):

| Module | Responsibility |
|---|---|
| `plane_segmentation.py` | `segment_single_plane(cloud, distance_threshold, ransac_n, num_iterations)` → `PlaneSegmentationResult`. A thin, validated wrapper around Open3D's `PointCloud.segment_plane`. Normalizes the returned normal to unit length but treats its sign as ambiguous (a plane fit has no inherent "front" side). Never mutates the input cloud. |
| `multi_plane_detector.py` | `detect_planes(cloud, distance_threshold, ransac_n, num_iterations, max_planes=None, min_inlier_count=None, min_inlier_fraction=None, min_remaining_points=None)` → `MultiPlaneDetectionResult`. Repeatedly applies Stage 3A to the shrinking unassigned remainder. At least one of `max_planes`/`min_inlier_count`/`min_inlier_fraction` is required, or it refuses to run (no stopping rule otherwise). Tracks indices back to the ORIGINAL cloud through every round, so every point ends up in exactly one plane's inliers or the final unassigned remainder — never both, never neither. |
| `plane_classifier.py` | `parse_up_axis(spec)`, `compute_scene_up_axis_range(cloud, up_axis)`, `describe_plane(plane, up_axis=None, scene_up_axis_range=None, **thresholds)` → `PlaneGeometryDescription`, `describe_detected_planes(...)`. Pure functions: centroid, bounding-box extent, planar RMS/max residual always computed; candidate classification (floor/ceiling/wall) only when an explicit `up_axis` AND a second, independent piece of evidence (position or vertical extent, relative to a caller-supplied scene range) are both present. With no `up_axis`, every plane is `"unclassified (no orientation reference supplied)"`. |
| `plane_detection_report.py` | `new_plane_detection_report(source_path, detection_result, descriptions, up_axis_label=None, scene_up_axis_range=None)` → `PlaneDetectionReport`; `write_plane_detection_report(report, destination, source_scan_path, overwrite=False)`. Its own JSON schema, deliberately separate from Virgin 2's `preprocessing_report.py` (see §9). Generates per-plane warnings (high RMS residual relative to `distance_threshold`; very low inlier support). |
| `cli_detect_planes.py` | New CLI, separate from `cli_inspect.py`/`cli_preprocess.py`: chains sample-free point-cloud input → `detect_planes` → `describe_detected_planes` → `new_plane_detection_report`. **Point-cloud inputs only** — a mesh input is refused with a pointer to `cli_preprocess.py`. `--visualize` colors each detected plane distinctly (legacy `draw_geometries`, on copies only) with the unassigned remainder in gray. `--save-planes-dir`/`--save-unassigned` reuse Virgin 2's `save_processed_point_cloud` rather than a third reimplementation of the same writer. |

Tests mirror this 1:1 in `backend/tests/`: `test_plane_segmentation.py`,
`test_multi_plane_detector.py`, `test_plane_classifier.py`,
`test_plane_detection_report.py`, `test_cli_detect_planes.py`. Same
conventions as Virgin 1/2: stdlib `unittest` only, synthetic fixtures
for exact-value/tolerance assertions, one real-data integration test
suite per module guarded by `@unittest.skipUnless` (point-cloud module
tests use `scans/processed/barracks_cloud.ply` from Virgin 2, not the
raw OBJ — consistent with this milestone's point-cloud-only scope).

## 3. Current repository structure (new since Virgin 2)

```
SCANDALO/
├── backend/
│   ├── cli_detect_planes.py              Virgin 3 CLI
│   ├── geometry/
│   │   ├── plane_segmentation.py         Virgin 3, Stage 3A
│   │   ├── multi_plane_detector.py       Virgin 3, Stage 3B
│   │   ├── plane_classifier.py           Virgin 3, Stage 3C
│   │   └── plane_detection_report.py     Virgin 3, Stage 3D
│   └── tests/
│       ├── test_plane_segmentation.py
│       ├── test_multi_plane_detector.py
│       ├── test_plane_classifier.py
│       ├── test_plane_detection_report.py
│       └── test_cli_detect_planes.py
├── scans/processed/                       (local-only, git-ignored)
│   ├── barracks_planes.json               Virgin 3 real-run report
│   ├── barracks_planes/plane_00..05.ply   Virgin 3 per-plane clouds
│   └── barracks_unassigned.ply            Virgin 3 unassigned remainder
└── docs/virgin3_handoff.md                this file
```
`backend/ai/`, `backend/measurements/`, and `website/` are still empty
placeholders for later phases. `backend/main.py` is still empty.

## 4. Environment versions

Unchanged from Virgin 1/2 and re-verified this session: Python 3.12.10,
Open3D 0.20.0, NumPy 2.5.5, CPU-only (`o3d.core.cuda.is_available()` is
`False`). No new dependency was added — every new module uses only
Open3D, NumPy, and the Python standard library.

## 5. Automated test results

```powershell
.venv312\Scripts\python.exe -m unittest discover -s backend/tests -t backend -v
```
**283/283 passed**, re-run immediately before and after the push, with
the real scan and Virgin 2's processed cloud present locally (0 skips).

| Suite | Tests |
|---|---|
| Virgin 1 + Virgin 2 (baseline) | 173 |
| `test_plane_segmentation.py` (3A) | 22 |
| `test_multi_plane_detector.py` (3B) | 23 |
| `test_plane_classifier.py` (3C) | 28 |
| `test_plane_detection_report.py` (3D) | 17 |
| `test_cli_detect_planes.py` (3E) | 20 |
| **Total** | **283** |

No regressions in any Virgin 1/2 test.

## 6. RANSAC parameters and real-scan findings

Command actually run against Virgin 2's processed cloud:
```powershell
.venv312\Scripts\python.exe backend\cli_detect_planes.py "scans/processed/barracks_cloud.ply" --distance-threshold 0.02 --num-iterations 1000 --max-planes 6 --min-inlier-count 2000 --report "scans/processed/barracks_planes.json" --save-planes-dir "scans/processed/barracks_planes" --save-unassigned "scans/processed/barracks_unassigned.ply"
```
Rationale: `distance_threshold=0.02` matches the scale Virgin 2 already
validated on this same file (its `voxel_size`); `ransac_n=3` is the
geometric minimum for a plane fit; `num_iterations=1000` is a
convergence/speed tradeoff, not scale-dependent; `max_planes=6` and
`min_inlier_count=2000` (~1.3% of the cloud) bound runtime and avoid
decomposing into spurious minor planes. **No `--up-axis` was given for
this canonical run** — see §8.

Runtime: **2.9 seconds wall-clock** for the full run (load, 6 RANSAC
rounds, classification pass, report write, 7 output files written).

## 7. The six detected planes

| Plane | Normal | Inliers | % of cloud | RMS residual | Max residual |
|---|---|---|---|---|---|
| 0 | (0.006, 0.007, 1.000) | 30,979 | 19.83% | 0.00735 | 0.0240 |
| 1 | (0.001, 0.002, 1.000) | 29,463 | 18.86% | 0.00759 | 0.0274 |
| 2 | (0.911, 0.412, −0.003) | 22,260 | 14.25% | 0.00891 | 0.0275 |
| 3 | (0.934, 0.357, 0.004) | 16,205 | 10.37% | 0.01010 ⚠ | 0.0266 |
| 4 | (−0.360, 0.933, 0.005) | 10,689 | 6.84% | 0.00707 | 0.0247 |
| 5 | (−0.376, 0.926, −0.007) | 10,701 | 6.85% | 0.00696 | 0.0255 |

⚠ Plane 3 triggered the automatic "RMS residual exceeds 50% of
`distance_threshold`" warning — a looser fit than the other five.

Geometrically: planes 0/1 are near-horizontal but at different offsets
(two distinct horizontal surfaces); planes 2/3 share one orientation
family and 4/5 another, roughly perpendicular to the first — consistent
with a floor/ceiling pair and two wall directions. **This is a visual
reading of the numbers, not a classification the code asserted** (no
up-axis was given in this run — see §8). The user manually inspected
`--visualize` output on the real cloud and confirmed the major planar
regions, including roof and exterior wall regions, are visibly
separated; gray unassigned areas and irregular plane boundaries are
understood as current, expected limitations of this detection budget.

## 8. Unassigned points, up-axis handling, and classification

**Unassigned: 35,931 of 156,228 points (23.0%)**, stopping reason
`max_planes_reached` — not every surface in the scan was captured
within a 6-plane, ≥2,000-inlier budget; raising `--max-planes` or
lowering `--min-inlier-count` would find more (smaller, possibly
noisier) planes, at more runtime cost.

Per CLAUDE.md §3/§8 (do not assume the scan's Z-axis is real-world
gravity), **classification requires an explicit, caller-supplied
`up_axis`; there is no default.** Without one, every plane is reported
`"unclassified (no orientation reference supplied)"` — the canonical
real-run report above has no up-axis and therefore no classification
labels. A separate **exploratory** run with `--up-axis +z` (not saved
as a project deliverable — written to a scratch file only) illustrated
the feature end-to-end:

| Plane | Classification (assuming +z is up) |
|---|---|
| 0 | ceiling_candidate |
| 1 | floor_candidate |
| 2, 3, 4, 5 | wall_candidate |

Even with an up-axis supplied, classification never fires on
orientation alone: a horizontal plane needs its centroid near one
extreme of the scene's own extent along `up_axis` to become a
floor/ceiling candidate; a vertical plane needs its own extent along
`up_axis` to cover a meaningful fraction of the scene's total extent to
become a wall candidate. Every label is explicitly a **candidate**,
never a verified physical component — and multiple disconnected
physical surfaces can share one fitted plane equation (the module
docstrings in `multi_plane_detector.py` and `plane_classifier.py` both
carry this caution).

## 9. Visualization behavior

`--visualize` opens Open3D's legacy `draw_geometries()` viewer (same
constraints as Virgin 1's visualizer — see that handoff's §6) with one
distinctly-colored point cloud per detected plane (an 8-color palette,
cycling if more than 8 planes) plus the unassigned remainder in neutral
gray. Colors are assigned by plane index, not by classification — a
`floor_candidate` and a `wall_candidate` get whatever color their index
maps to, not a role-based color scheme. Painting is done on **copies**
of each plane's/remainder's point cloud (`o3d.geometry.PointCloud(...)`
copy constructor, verified this session to leave the source untouched);
the detection result's own geometry is never mutated for display.

## 10. Git status

```
accff3e  Virgin 3 Stage 3E: Point-cloud-only CLI with visualization and export
```
Pushed to `origin/main` via a clean fast-forward (`324d9e5..accff3e`,
no force, no conflicts) — confirmed via `git fetch` + `git rev-parse`
that local `main` and `origin/main` are both exactly `accff3e`.
`git status` reports a clean working tree. The only untracked-but-ignored
files are the real scan, Virgin 2's processed outputs, and this
session's new Virgin 3 outputs (`barracks_planes.json`,
`barracks_planes/plane_00..05.ply`, `barracks_unassigned.ply`), all
correctly excluded by the existing `.gitignore` — no `.gitignore` change
was needed.

Commit history for this milestone:
```
accff3e Virgin 3 Stage 3E: Point-cloud-only CLI with visualization and export
26de2af Virgin 3 Stage 3D: Dedicated plane-detection JSON reporting
4be5aba Virgin 3 Stage 3C: Plane geometry, residuals, and conservative classification
a603d13 Virgin 3 Stage 3B: Iterative multi-plane detector
3c24e37 Virgin 3 Stage 3A: Validated single-plane RANSAC wrapper
```
This handoff document itself (`docs/virgin3_handoff.md`) is committed
separately, in its own commit, after this push — documentation only, no
source changes.

## 11. Known limitations

1. **RANSAC is stochastic.** Re-running the same parameters can yield
   slightly different inlier counts and a slightly different unassigned
   total (observed directly: 35,931 vs. 36,990 unassigned points between
   the canonical and exploratory real-scan runs, same parameters except
   `--up-axis`). Synthetic tests account for this with tolerances, never
   exact-count equality on recovered inlier sizes.
2. **No ground truth.** Nothing here confirms a detected plane
   corresponds to an actual physical wall/floor with correct real-world
   dimensions. A RANSAC plane is a geometric candidate; CLAUDE.md §8's
   "a bounding box is not automatically a validated physical dimension"
   applies equally to every extent/centroid value this milestone reports.
3. **Shared/near-duplicate plane equations are expected, not a bug.**
   Two of the six real-scan planes are near-parallel but distinct
   offsets (0/1), and two pairs share an orientation family (2/3, 4/5) —
   consistent with the explicit design caution that a fitted plane
   equation is not automatically one physical building component.
4. **The Virgin 2 `total_points_removed_across_stages` bug remains open
   and untouched.** It lives only in `preprocessing_report.py`, which
   Virgin 3 never imports or modifies (`plane_detection_report.py` has
   its own, separate schema — see Virgin 2's handoff §8 item 4 for the
   original bug description). Still pending a dedicated fix whenever the
   project owner wants it addressed.
5. All Virgin 1/2 limitations (vertex-count discrepancy, legacy-visualizer
   texture-slot quirk, Filament renderer unusable on this machine,
   texture-derived color never surviving sampling, unverified coordinate
   units) remain unchanged and unrelated to Virgin 3's own code.
6. **23% of the real cloud is unassigned** at the chosen detection
   budget (`max_planes=6`, `min_inlier_count=2000`) — there may be real
   additional surfaces not captured; this is a parameter choice, not a
   capability limit of the detector itself.

## 12. Proposed Virgin 4 scope

Per CLAUDE.md's roadmap, **Phase 4 — Enhanced measurement engine**
(manual geometric measurement / "ruler" foundation) is the natural next
step, now that Virgin 3 provides detected planes with known geometry
(normals, centroids, extents, residuals) to snap or reference against.
A reasonable, narrow Virgin 4 slice, consistent with how Virgin 1–3 were
each scoped:

- Point-to-point distance measurement directly on a loaded point cloud
  or on Virgin 3's detected-plane output (raw Euclidean distance between
  two user-selected points, reported in the scan's own unverified
  coordinate units — no unit conversion, no claim of physical accuracy).
- Basic snapping to a detected plane's nearest point or projected point
  (using Virgin 3's `DetectedPlane`/`PlaneGeometryDescription` output),
  distinct from an arbitrary raw point-cloud pick.
- Corner/edge-candidate detection would likely need its own sub-stage
  (intersections of two detected planes, or boundary points of one
  plane's inlier set) — probably too large for a single Virgin 4 stage
  and may need splitting, the same way Virgin 2 and Virgin 3 each were.
- Explicitly **not** claiming any measurement is validated against a
  physical reference, and **not** attempting automatic edge/corner
  detection beyond simple plane-intersection geometry in this first
  slice — CLAUDE.md §6 says automatic snapping assists the user, it
  never replaces user judgment, and "never claim that automatic edge
  detection is perfect."

As with every prior milestone, this needs its own staged breakdown and
explicit project-owner approval before any implementation begins.
**Virgin 4 has not been started.**
