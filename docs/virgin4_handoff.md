# SCANDALO — Virgin 4 Handoff

Read alongside `CLAUDE.md` (master project instructions),
`docs/virgin1_handoff.md`, `docs/virgin2_handoff.md`, and
`docs/virgin3_handoff.md`. This document covers only what those three
do not already state: Virgin 4's scope, what was built and decided,
the real-scan findings, the viewer's limitations and the explicit
decision not to keep expanding it, and what is carried forward.

## 1. Completed milestone

**Virgin 4 — Manual Point-to-Point Measurement Foundation: complete,
in five build stages plus three post-review fix commits.**

| Commit | Scope |
|---|---|
| 4A | Measurement endpoint data structures and provenance (`MeasurementPoint`, `EndpointProvenance`) |
| 4B | Non-mutating Euclidean point-to-point distance engine |
| 4C | Plane snapping with source-correspondence rejection |
| 4D | Measurement quality and provenance reporting |
| 4E | Measurement JSON report, CLI, and visualization |
| fix 1 | Visualization readability (cylinder instead of a thin line) and a plane-snap safety review (centroid/extent correspondence checks, a "lacks nearby observed support" warning, a false-positive-warning fix) |
| fix 2 | Distance label was genuinely invisible (white-on-white background; a scaling bug that shrank rendered character height ~16x) |
| fix 3 | Distance label orientation, placement, and contrast (camera-facing billboard attempt, placement away from the cloud's own centroid, opaque contrast card) |

This is the Phase 4 slice Virgin 3's own handoff (§12) proposed:
manual point-to-point distance measurement, in the scan's own
unverified coordinate units, with optional snapping to a Virgin
3-detected plane. It does **not** implement corner/edge-candidate
detection beyond simple plane snapping, AI-assisted measurement target
identification (CLAUDE.md §6/§5C), or the website (Phase 5) — all
remain out of scope. Each of the five build stages was implemented,
tested, and committed as its own checkpoint (full regression suite
re-run before each), matching Virgin 1–3's convention. The three fix
commits were each driven by the project owner manually testing
`--visualize` and reporting a specific, concrete problem — not
speculative polish.

## 2. New modules and their responsibilities

All under `backend/measurements/` (new package, with its own
`__init__.py`) and `backend/cli_measure.py`, alongside Virgin 1–3's
modules (none of which were modified):

| Module | Responsibility |
|---|---|
| `measurement_point.py` | `MeasurementPoint` (frozen dataclass: `coordinate`, `provenance`, `source_label`, `source_index`, `nearest_observed_distance`, `details`); `EndpointProvenance` enum (`OBSERVED_POINT`, `USER_COORDINATE`, `PROJECTED_POINT`); `point_from_cloud_index(cloud, index, source_label)`; `point_from_coordinate(coordinate, source_label, reference_cloud=None)`. Never mutates the input cloud or invents a coordinate. |
| `distance_measurement.py` | `PointToPointMeasurement` (frozen: `point_a`, `point_b`, `distance`, `delta`, `midpoint`, `coordinate_units="unverified"`); `measure_point_to_point(point_a, point_b)` — pure float-array math, permits zero-distance as a valid (not erroneous) result. |
| `plane_snapping.py` | `PlaneCorrespondence` (frozen, includes `plane_footprint_diagonal`); `verify_plane_correspondence(plane_cloud, report, plane_index, scan_path, angle_tolerance_deg=10.0, centroid_tolerance_fraction=0.05, extent_tolerance_fraction=0.10)` — five independent checks (source path, inlier count, normal angle, centroid consistency, extent consistency), **rejects** (never just warns) on any mismatch; `snap_to_plane(point, plane_cloud, correspondence, mode, source_label)` — `"nearest"` (an actually-observed point) or `"projected"` (a PCA-plane projection, never mislabeled as observed). The module docstring explicitly qualifies these as consistency heuristics, not a cryptographic proof of identity — see §8 item 3. |
| `measurement_quality.py` | `MeasurementQualityReport`/`EndpointQualityNote`; `build_measurement_quality_report(...)` — four standing notes every report carries (sampling limitation, unverified units, no accuracy validation, plane-fit-quality-only), plus situational warnings: different-source endpoints, an off-surface user coordinate, a zero-distance result, and a "projected point lacks nearby observed support" warning (>10% of the plane's own footprint diagonal away from its nearest real inlier — flags extrapolation beyond the plane's actual scanned extent). |
| `measurement_report.py` | `MeasurementReport`/`new_measurement_report(...)`/`write_measurement_report(...)` — same JSON-report and overwrite/original-scan-protection conventions as every prior report module (reuses `geometry.point_cloud_writer.is_inside_original_scans_dir`). |
| `cli_measure.py` | New CLI, separate from `cli_inspect.py`/`cli_preprocess.py`/`cli_detect_planes.py`. **Point-cloud inputs only.** Endpoints given by `--point-*-index` or `--point-*-coordinate`; optional `--snap-*-plane-report`/`--snap-*-plane-cloud`/`--snap-*-plane-index`/`--snap-*-mode` (all four required together). `--report PATH [--overwrite-report]` writes a `MeasurementReport`. `--visualize` opens an interactive Open3D legacy viewer — see §7 for exactly what it draws and its limitations. **Interactive 3D point picking is NOT implemented** — endpoints are specified only via the flags above; this is documented in the module docstring, not silently omitted. |

Tests mirror this 1:1 in `backend/tests/`: `test_measurement_point.py`,
`test_distance_measurement.py`, `test_plane_snapping.py`,
`test_measurement_quality.py`, `test_measurement_report.py`,
`test_cli_measure.py`. Same conventions as Virgin 1–3: stdlib
`unittest` only, synthetic fixtures for exact-value/tolerance
assertions, real-data integration tests guarded by
`@unittest.skipUnless` against Virgin 2/3's real processed-cloud and
plane-report outputs. `--visualize`'s interactive behavior is
monkeypatched in tests (first with a stub for
`draw_geometries()`, later — once `run()` switched to building its own
`Visualizer()` for the camera-facing billboard, fix 3 — with a
`_FakeVisualizer` stand-in) so no automated test ever opens a real GUI
window; the genuinely interactive parts (does it look right on
screen?) were verified by the project owner manually running
`--visualize`, three separate times, each surfacing a real, distinct
problem (thin line/no label; invisible label; tilted/buried label) —
see §7.

## 3. Current repository structure (new since Virgin 3)

```
SCANDALO/
├── backend/
│   ├── cli_measure.py                    Virgin 4 CLI
│   ├── measurements/                     new package
│   │   ├── __init__.py
│   │   ├── measurement_point.py
│   │   ├── distance_measurement.py
│   │   ├── plane_snapping.py
│   │   ├── measurement_quality.py
│   │   └── measurement_report.py
│   └── tests/
│       ├── test_measurement_point.py
│       ├── test_distance_measurement.py
│       ├── test_plane_snapping.py
│       ├── test_measurement_quality.py
│       ├── test_measurement_report.py
│       └── test_cli_measure.py
├── scans/processed/                       (local-only, git-ignored)
│   ├── barracks_measurement_observed.json  Virgin 4 real-run reports
│   ├── barracks_measurement_nearest.json
│   └── barracks_measurement_projected.json
└── docs/virgin4_handoff.md                 this file
```
`backend/ai/` and `website/` are still empty placeholders for later
phases. `backend/main.py` is still empty.

## 4. Environment versions

Unchanged from Virgin 1–3 and re-verified this session: Python
3.12.10, Open3D 0.20.0, NumPy 2.5.5, CPU-only
(`o3d.core.cuda.is_available()` is `False`). No new dependency was
added — every new module uses only Open3D, NumPy, and the Python
standard library (the camera-facing billboard in fix 3 uses Open3D's
own `register_animation_callback`/`get_view_control`/`update_geometry`
API, not a new package).

## 5. Automated test results

```powershell
.venv312\Scripts\python.exe -m unittest discover -s backend/tests -t backend -v
```
**431/431 passed**, re-run after every commit in this milestone
(including each of the three fix commits), with the real scan and
Virgin 2/3's processed outputs present locally (0 skips).

| Suite | Tests |
|---|---|
| Virgin 1 + Virgin 2 + Virgin 3 (baseline) | 283 |
| `test_measurement_point.py` (4A) | 33 |
| `test_distance_measurement.py` (4B) | 19 |
| `test_plane_snapping.py` (4C + fix 1's centroid/extent checks) | 34 |
| `test_measurement_quality.py` (4D + fix 1's support warning) | 19 |
| `test_measurement_report.py` (4E) | 12 |
| `test_cli_measure.py` (4E + all three visualization fixes) | 31 |
| **Total** | **431** |

No regressions in any Virgin 1/2/3 test.

## 6. Real-scan demonstration

Commands actually run against Virgin 2/3's real outputs
(`scans/processed/barracks_cloud.ply`, `barracks_planes.json`,
`barracks_planes/plane_00.ply`):

```powershell
# Plain index-to-index measurement, no snapping.
.venv312\Scripts\python.exe backend\cli_measure.py "scans/processed/barracks_cloud.ply" --point-a-index 0 --point-b-index 1000 --report "scans/processed/barracks_measurement_observed.json"

# Point B snapped to detected plane 0, "nearest" mode (an actually-observed point).
.venv312\Scripts\python.exe backend\cli_measure.py "scans/processed/barracks_cloud.ply" --point-a-index 0 --point-b-coordinate "2.419038,3.200351,2.166238" --snap-b-plane-report "scans/processed/barracks_planes.json" --snap-b-plane-cloud "scans/processed/barracks_planes/plane_00.ply" --snap-b-plane-index 0 --snap-b-mode nearest --report "scans/processed/barracks_measurement_nearest.json"

# Same point B, "projected" mode (a PCA-plane projection, never labeled observed).
.venv312\Scripts\python.exe backend\cli_measure.py "scans/processed/barracks_cloud.ply" --point-a-index 0 --point-b-coordinate "2.419038,3.200351,2.166238" --snap-b-plane-report "scans/processed/barracks_planes.json" --snap-b-plane-cloud "scans/processed/barracks_planes/plane_00.ply" --snap-b-plane-index 0 --snap-b-mode projected --report "scans/processed/barracks_measurement_projected.json"
```

Results: observed-to-observed distance `1.543833366166063`;
nearest-snap distance `2.9144810094278983` (displacement
`0.5006895738580093`); projected-snap distance `2.9156556319832414`
(displacement `0.4999996909086271`). All three in the scan's own
unverified coordinate units — no meters/centimeters claim is made
anywhere in this project (CLAUDE.md §8).

## 7. Visualization: what it does, and the decision not to expand it

`--visualize` opens an Open3D **legacy** viewer (never the
Filament/OffscreenRenderer path — confirmed non-functional on this
machine in Virgin 1) showing: the point cloud (gray), a red sphere at
point A, a blue sphere at point B, a yellow cylinder connecting them
(for a nonzero-length measurement), and a black-on-white distance
label pushed away from the cloud's own dense bulk. `run()` builds its
own `o3d.visualization.Visualizer()` (rather than the one-line
`draw_geometries()` helper used elsewhere in this project) specifically
so it can register a per-frame callback that re-orients the label to
face the current camera — the legacy renderer has no built-in
camera-facing/billboard primitive, so this is a manual per-frame
workaround, not a first-class feature of the renderer.

**Decision (this session, after three rounds of manual testing):**
**do not keep expanding this viewer into a full user-facing UI.** The
project owner manually tested `--visualize` three times; each time it
surfaced a different, real problem (too-thin line and no readout; an
invisible label; a tilted/hard-to-read/sometimes-obscured label even
after fixing the first two), and even with those fixed, the legacy
viewer's camera controls remain rough and the overall experience is
not suitable as SCANDALO's eventual measurement interface (CLAUDE.md
§7's "independent website" and "enhanced ruler" are a materially
different kind of UI, not an incremental extension of this debugging
viewer). `--visualize` is retained **only as a technical/debugging
preview** of the underlying measurement engine, not as a feature to
keep polishing. The measurement engine itself (`measurements/`
package) does not depend on the viewer in any way and is unaffected by
this decision.

The terminal always prints the measured distance and its (unverified)
coordinate units immediately before the viewer opens, and this
remains the **reliable** fallback regardless of how the in-viewer
label renders from any given camera angle — this did not change across
any of the three fixes and does not depend on the viewer's camera
controls or the billboard attempt working correctly.

## 8. Known limitations

1. **The Open3D legacy viewer is not, and will not become, the
   project's user-facing measurement interface** (see §7). Its camera
   controls (orbit/pan/zoom) are Open3D's default mouse bindings, not
   something this project customized or smoothed, and they are rough.
   There is no reset-view control exposed by this CLI. This is now an
   explicit, carried-forward Virgin 5 requirement (§10 item 2), not an
   oversight.
2. **No interactive 3D point picking.** Endpoints are specified only
   via `--point-*-index`/`--point-*-coordinate`; clicking a point in
   the viewer does nothing. Carried forward as Virgin 5 requirement
   §10 item 3.
3. **Plane-correspondence checks are heuristics, not a proof of
   identity.** `verify_plane_correspondence()`'s five checks (source
   path, inlier count, normal angle, centroid consistency, extent
   consistency) make it very unlikely that a mismatched plane
   cloud/report pair is accepted, but there is no stored hash or
   per-point identity check available from Virgin 3's JSON report
   schema (which stores no per-point data at all — see Virgin 3's
   handoff §2's `plane_detection_report.py` entry). The module
   docstring states this explicitly.
4. **No scale calibration anywhere in this project.** Every distance
   this milestone reports is in the scan's own unverified coordinate
   units; CLAUDE.md §8's "never claim centimeter/millimeter-level
   accuracy" is enforced by `measurement_quality.py`'s standing notes
   on every report, not by any numeric conversion.
5. **RANSAC-derived plane data (Virgin 3) is stochastic** — snapping to
   a re-run's plane output may differ slightly from an earlier run's,
   even with identical parameters; this is Virgin 3's known limitation
   (its handoff §11 item 1), inherited here unchanged.
6. All Virgin 1/2/3 limitations (vertex-count discrepancy, legacy
   visualizer texture-slot quirk, Filament renderer unusable on this
   machine, unverified coordinate units, the open/untouched Virgin 2
   `total_points_removed_across_stages` bug) remain unchanged and
   unrelated to Virgin 4's own code.
7. **The camera-facing billboard attempt (fix 3) could not be verified
   by an automated test** — it requires a live GUI event loop. Its
   underlying vector math (`_billboard_rotation_matrix`,
   `_compute_label_placement`) is unit-tested directly, and the
   project owner's three rounds of manual testing are the only
   end-to-end verification this feature has received. Per the
   decision in §7, no further iteration on this specific mechanism is
   planned for Virgin 4 or carried into Virgin 5 as-is — Virgin 5 is
   expected to use a different, purpose-built viewer (§10) rather than
   extend this one further.

## 9. Git status

```
8fc4ab7  Virgin 4 fix: label orientation, placement, and contrast
41e2f28  Virgin 4 fix: distance label was genuinely invisible, not just small
0172a10  Virgin 4 fix: visualization readability and plane-snap safety review
374bac8  Virgin 4 Stage 4E: Measurement JSON report, CLI, and visualization
a0af87c  Virgin 4 Stage 4D: Measurement quality and provenance reporting
afedd2e  Virgin 4 Stage 4C: Plane snapping with source-correspondence rejection
1ea90b8  Virgin 4 Stage 4B: Non-mutating Euclidean point-to-point distance engine
f8ea568  Virgin 4 Stage 4A: Measurement endpoint data structures and provenance
```
**Eight** source/test commits — not six. None of the five original
Stage 4A–4E commits were amended, rebased, or rewritten by any of the
three fix commits; each fix landed as its own new commit, on top,
exactly as instructed throughout this milestone. The only
untracked-but-ignored files are the real scan, Virgin 2/3's processed
outputs, and this session's Virgin 4 measurement-report outputs (§3),
all correctly excluded by the existing `.gitignore` — no `.gitignore`
change was needed. No commit in this milestone touches `.venv`,
contains a secret/credential, or modifies an original scan file
(verified by a pattern scan across every commit's diff before the
push below).

**Push status: the eight commits above were approved and pushed as a
clean fast-forward** — `git push origin 8fc4ab7:refs/heads/main`,
`8863cba..8fc4ab7`, no force used. Confirmed via `git fetch origin
main` + `git rev-parse origin/main` immediately afterward: `origin/main`
is exactly `8fc4ab7`, matching local `main` at that point. This
document was written, and is committed, **after** that push, as
instructed, so its own commit lands strictly on top and is pushed
separately — see §9.1.

### 9.1 This document's own commit

This handoff is committed as its own documentation-only commit (no
source changes), on top of `8fc4ab7`, and pushed in a second, separate
fast-forward immediately after the source push above was confirmed.
See the final report delivered to the project owner for this commit's
exact hash.

## 10. Proposed Virgin 5 scope (carried forward by explicit instruction)

Per the project owner's decision in §7, Virgin 5 is **not** a
continuation of the Open3D legacy viewer — it is a from-scratch,
purpose-built interactive viewer. Virgin 5 has **not been started**.
Requirements carried forward, verbatim as given:

1. Interactive viewer displaying actual scanned geometry.
2. Smooth orbit, pan, zoom, and reset-view controls.
3. Mouse-based picking of real 3D scan points.
4. A clearly readable measurement label that stays visible.
5. Reuse the existing Virgin 4 measurement calculations and provenance
   rules (`measurements/` package: `measurement_point.py`,
   `distance_measurement.py`, `plane_snapping.py`,
   `measurement_quality.py`, `measurement_report.py`) rather than
   reimplementing them.
6. No hardcoded/mock geometry or invented dimensions.

As with every prior milestone, this needs its own staged breakdown and
explicit project-owner approval before any implementation begins.
