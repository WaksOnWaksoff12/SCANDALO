# SCANDALO — Virgin 6 Handoff

**Status: implementation complete, tested, manually reviewed, and
approved. Pushed to `origin/main` at commit `83da608` (fast-forward
`03cc597..83da608`, 8 commits, no divergence, no force-push). Local
`main` and `origin/main` are synchronized.**

**Addendum (post-review UI fix):** after the project owner's manual
visual review of the real barracks overlay (all 3 candidates
clustering near the scan's center from the default camera angle, two
labels overlapping, the evidence panel too large), a focused follow-up
UI fix was implemented, tested, and approved -- see section 17.

## 17. Post-review UI fix

The project owner's manual browser review confirmed the Stage 6A–6F
pipeline itself worked (data loads, toggle works, three candidates
render, evidence panel shows rejection reasons, units correctly marked
unverified) but flagged four visual issues: the three candidate
lines/labels clustering and overlapping near the scan's center, a
label hard to see, and the evidence panel occupying too much viewer
space. Fix, commit `0db057f` (frontend-only, no backend/geometry
change):

- **Candidate selector** (`website/src/dimensionOverlay.js`'s new
  `candidateSelectOptions()`/`findCandidateByKey()`, wired into
  `main.js` via a new toolbar `<select>`): view one candidate at a
  time (3D overlay rebuilt to show only it, evidence panel headed
  "Selected: planes A <-> B") or "All", as before.
- **Collapsible rejection log and notes**: both are now `<details>`
  elements, collapsed by default -- the panel's default footprint is
  now just the summary line + the selected candidate's own evidence.
- **Toolbar/label z-index**: the CSS2D label layer now paints above
  the toolbar (toolbar `z-index:10`, labels `z-index:20`), so a label
  can no longer be visually covered by it regardless of camera angle.
- **A real bug found and fixed during manual retesting**: switching
  the new selector left the *previous* candidate's label frozen on
  screen, because `clearDimensionCandidates()` only called
  `scene.remove()` on the overlay's parent `Group` -- Three.js's
  `CSS2DObject` only removes its own DOM element in response to a
  `'removed'` event dispatched on *itself*, which never fires for a
  label removed only indirectly (as a descendant of a removed
  ancestor). Each label's DOM element is now removed explicitly
  before the group is torn down.

**Testing**: 6 new Vitest tests (`candidateSelectOptions`/
`findCandidateByKey`); full frontend suite 42/42 passing; production
build succeeds; full Python suite re-run unchanged (552 passed, 1
skip -- no backend file touched). Manually re-verified in-browser
against the real `barracks_cloud` report: the selector cleanly
isolates one candidate at a time (confirmed the stale-label bug is
gone), "All" mode still shows all three, the rejection log/notes
collapse by default, switching scans resets the selector correctly,
and the manual ruler/orbit/zoom/reset controls are fully unaffected.

**Approved and pushed to `origin/main` along with the rest of this
milestone (section 15); Virgin 7 not started.**

## 1. Completed milestone

**Virgin 6: Automatic Geometric Dimension Candidates and Website
Overlays.** Given the plane-detection output already produced by
Virgin 3 (RANSAC-fitted planes, each independently PCA-verified by
Virgin 4's `verify_plane_correspondence`), this milestone adds a
conventional-geometry pass that proposes **dimension candidates**:
pairs of planes that are parallel, overlapping, well-separated, and
well-supported enough to be worth showing a human as "these two
surfaces face each other at this distance" — with full, un-hidden
evidence for every pair considered, accepted or rejected. These
candidates are then served read-only through Flask and drawn as a
toggleable overlay in the website, visually distinct from the existing
manual ruler.

**Every part of Virgin 1–5 (manual point-picking, manual plane
snapping, the measurement API, the existing website) is unchanged and
confirmed still working (section 7, section 11).**

## 2. Architecture

```
plane_detection_report.json  +  plane_<NN>.ply files   (Virgin 3)
            |
            v
  verify_plane_correspondence()   (Virgin 4, reused as-is)
            |
            v
  find_dimension_candidates()     (Stage 6A: backend/geometry/dimension_candidates.py)
            |
            v
  DimensionCandidateReport         (Stage 6B: backend/geometry/dimension_candidate_report.py)
            |
            v
  cli_detect_dimensions.py         (Stage 6C) --writes--> <name>_dimension_candidates.json
            |
            v
  GET /api/scans/<name>/dimension-candidates   (Stage 6D: backend/web/dimension_routes.py)
            |         (re-checks SHA-256 freshness before serving; 409 if stale)
            v
  website overlay toggle + evidence panel      (Stage 6E: website/src/dimensionOverlay.js + viewer.js + main.js)
```

A candidate is never computed live by the Flask server. The CLI
(Stage 6C) is the only thing that ever runs the geometry; Flask only
reads back a JSON file it already wrote, after confirming the files it
was built from have not changed since.

## 3. New dependencies

**None.** No addition to `requirements.txt` or `website/package.json`.
The 2D overlap approximation is NumPy-only (Gram-Schmidt tangent basis
+ axis-aligned bounding-box intersection); SHA-256 hashing uses the
Python standard library's `hashlib`.

## 4. New backend modules

| File | Purpose |
|---|---|
| `backend/geometry/dimension_candidates.py` | Core pure-function geometry engine: `find_dimension_candidates()`, `DimensionCandidate`/`DimensionCandidateEndpoint`/`RejectedPlanePair` dataclasses. |
| `backend/geometry/dimension_candidate_report.py` | JSON report schema, SHA-256 artifact hashing, `find_staleness_mismatches()`. |
| `backend/cli_detect_dimensions.py` | CLI: loads scan + plane report + plane clouds, verifies correspondence, runs detection, writes the report. `--visualize` gives an Open3D debug preview. |
| `backend/web/plane_artifact_registry.py` | Allowlist boundary: resolves `<name>_dimension_candidates.json`; validates a report's own recorded `plane_detection_report_path`/`planes_dir` strings are contained within `scans/processed/` before a server-side freshness re-hash. |
| `backend/web/dimension_routes.py` | `GET /api/scans/<name>/dimension-candidates` — serves the precomputed report, 409s if stale, 404s if none exists. |

`backend/web/app.py` registers the one new blueprint (`dimensions_bp`)
alongside the existing two; nothing else in it changed.

## 5. New frontend

| File | Purpose |
|---|---|
| `website/src/dimensionOverlay.js` | Pure extraction/formatting functions over the report JSON (no THREE.js, no DOM). |
| `website/src/viewer.js` | Additive: `showDimensionCandidates()`/`setDimensionCandidatesVisible()`/`clearDimensionCandidates()` on `ScanViewer`, building one lifecycle-managed overlay `Group` (spheres + cylinder + CSS2D label per candidate), cleared on scan switch and `dispose()`. |
| `website/src/main.js` | Fetches the report after a scan loads (never blocking the scan itself); wires the toolbar toggle and evidence panel; its own request-token race guard. |
| `website/src/api.js` | `fetchDimensionCandidates()` thin wrapper. |
| `website/src/style.css`, `website/index.html` | Toggle control + evidence panel markup/styling. |

Manual point-picking, markers, measurement segment/label, camera
controls: **unmodified**, confirmed working in section 7/11.

## 6. Scope boundary: what the browser receives

Per the approved architecture, the browser never receives a raw
plane-cloud file through any route. `dimension_routes.py` reads the
plane-detection report and plane-cloud files **server-side only**, to
recompute their SHA-256 hashes for the freshness check; the HTTP
response body is exactly the candidate report's own JSON (candidates,
rejected pairs, evidence, notes) — the same JSON `cli_detect_dimensions.py`
wrote to disk, unchanged.

## 7. Automated test results

**Python: 552 tests passed, 1 skip, 0 failures.**
(`.venv312/Scripts/python.exe -m unittest discover -s backend/tests -t backend`)

| Stage | New tests | File |
|---|---|---|
| 6A | 25 | `backend/tests/test_dimension_candidates.py` |
| 6B | 20 | `backend/tests/test_dimension_candidate_report.py` |
| 6C | 10 | `backend/tests/test_cli_detect_dimensions.py` |
| 6D | 11 + 7 | `backend/tests/test_plane_artifact_registry.py`, `backend/tests/test_dimension_routes.py` |
| **Total new** | **73** | (479 Virgin 1–5 baseline + 73 = 552) |

The 1 skip is the pre-existing Virgin 1 skip (an environment-dependent
check unrelated to this milestone).

**Frontend: 42 tests passed** (25 Virgin 1–5 baseline + 11 new in Stage
6E + 6 new in the post-review UI fix, section 17 -- all in
`website/tests/dimensionOverlay.test.js`).

**Production build:** `npm run build` succeeds — `dist/assets/index-*.js`
585.21 kB (146.51 kB gzipped), one pre-existing Three.js chunk-size
warning (unchanged from Virgin 5, not introduced by this milestone).

Every real-scan-dependent test (`TestRealBarracksIntegration`,
`TestRealBarracksRun`, `TestDimensionCandidatesRouteRealScan`) ran —
not skipped — confirming the real barracks data and the generated
`barracks_cloud_dimension_candidates.json` are present and the whole
pipeline works against them, not only synthetic fixtures.

## 8. Real barracks candidate counts and rejection reasons

Produced by:
```
python backend/cli_detect_dimensions.py scans/processed/barracks_cloud.ply \
  --planes-report scans/processed/barracks_planes.json \
  --planes-dir scans/processed/barracks_planes \
  --angle-tolerance-deg 5 --min-overlap-fraction 0.20 \
  --min-support-fraction 0.03 --min-separation-multiplier 5 \
  --report scans/processed/barracks_cloud_dimension_candidates.json
```

Input: 6 planes (Virgin 3's `barracks_planes.json`), from a 156,228-point
scan, `distance_threshold = 0.02`. All 15 possible plane pairs (6 choose 2)
were considered.

**3 accepted candidates, 12 rejected pairs.**

| Plane pair | Separation | Angle | Overlap | Support A / B |
|---|---|---|---|---|
| 0 ↔ 1 | 2.45854 | 0.428° | 99.33% | 19.83% / 18.86% |
| 2 ↔ 3 | 2.88529 | 3.423° | 99.06% | 14.25% / 10.37% |
| 4 ↔ 5 | 5.74428 | 1.219° | 98.29% | 6.84% / 6.85% |

All 12 rejected pairs failed for the same reason: **not parallel
enough** (angles ranging 86.78°–89.89° against the 5° tolerance) — i.e.
every plane in this scan pairs cleanly with exactly one other
near-parallel plane (0↔1, 2↔3, 4↔5), and every cross-pair between those
three groups is correctly rejected as geometrically unrelated. No pair
was rejected for overlap, support, or degenerate separation in this
particular scan — that boundary has not yet been exercised against real
data (see Known limitations, item 3).

**This is not 3 wall widths, 3 room dimensions, or 3 validated
measurements.** It is 3 pairs of independently-fitted planes that
happen to face each other closely and consistently — see section 9 for
the standing notes every report carries to make this explicit.

## 9. Exact experimental threshold values used

These are the user-approved **exploratory** initial real-scan
parameters (not validated engineering standards):

| Parameter | Value | Meaning |
|---|---|---|
| `angle_tolerance_deg` | 5.0 | Max angle between two planes' normals to call them "parallel" |
| `min_overlap_fraction` | 0.20 | Min 2D tangent-plane overlap (intersection / smaller box's area) |
| `min_support_fraction` | 0.03 | Min inlier_count / original scan point count, per plane |
| `min_separation_multiplier` | 5.0 | Min separation = this × the plane-detection run's own `distance_threshold` (0.02 → 0.10 here) |
| `endpoint_support_warning_fraction` | 0.10 | Nearest-real-point check: warn above this fraction of a plane's footprint diagonal |
| `endpoint_support_rejection_fraction` | 0.30 | Same check: reject outright above this fraction |

Every one is a CLI flag with these exact values as its default (never
hidden); every generated report records the exact values used in its
own `parameters` field, so a report is self-describing even without
the command line that produced it.

## 10. Timing and performance

- `cli_detect_dimensions.py` against the real barracks data (6 planes,
  15 pairs, 156,228-point scan): **~1.8 seconds** end to end (load +
  verify + detect + write).
- Full Python regression (552 tests): ~143–150 seconds (unchanged
  order of magnitude from Virgin 5's 479).
- Frontend Vitest suite (42 tests): under 1 second.
- No GPU/CUDA used anywhere in this milestone (NumPy/PCA/RANSAC only,
  consistent with CLAUDE.md's CPU-only assumption).

## 11. Source-integrity and staleness behavior

Every report records SHA-256 hashes of the exact plane-detection report
and plane-cloud files it was generated from
(`metadata.artifact_hashes`). Before serving a report, `dimension_routes.py`
recomputes those hashes against what is **currently** on disk
(`find_staleness_mismatches()`) and refuses with **HTTP 409** (plus a
human-readable list of which file changed) rather than serving stale
candidates as current — demonstrated in
`TestDimensionCandidatesRoute.test_stale_report_is_rejected_with_409`
and `TestFindStalenessMismatches` (5 tests covering: no mismatch,
changed plane cloud, changed plane report, a missing file, and multiple
simultaneous mismatches). This matters because Virgin 3's RANSAC plane
detection is stochastic: re-running it can silently produce different
`plane_<NN>.ply` files under the same names, which would otherwise make
an old candidate report describe planes that no longer exist in that
form.

## 12. Website visualization instructions

```powershell
# Terminal 1, from the project root -- the backend API (127.0.0.1:5000)
.venv312\Scripts\python.exe backend\server.py

# Terminal 2, from website/ -- the dev server (127.0.0.1:5173, proxies /api/*)
npm run dev
```

1. Open `http://127.0.0.1:5173`. The scan loads as in Virgin 5.
2. A new **"Dimension candidates"** checkbox appears in the toolbar. It
   is disabled (grayed out) until a report has been fetched for the
   current scan; it is enabled automatically the moment one loads
   successfully.
3. Check it: green endpoint spheres + a teal connecting cylinder appear
   for each accepted candidate, with a teal distance label at its
   midpoint — visually distinct from the manual ruler's red/blue
   markers and yellow segment. An evidence panel appears bottom-right
   listing every accepted candidate's full evidence, every rejected
   pair's reason(s), and the report's own standing notes.
4. Uncheck it: the overlay and evidence panel both disappear instantly
   (no re-fetch; the overlay was already built).
5. Manual point-to-point measurement (click two points) works exactly
   as in Virgin 5, independently of the toggle's state.
6. Switching scans (the dropdown) clears everything — selection,
   measurement, and the dimension overlay — and starts a fresh fetch
   for the newly selected scan.

To regenerate `barracks_cloud_dimension_candidates.json` (e.g. after
re-running plane detection):
```powershell
.venv312\Scripts\python.exe backend\cli_detect_dimensions.py scans\processed\barracks_cloud.ply `
  --planes-report scans\processed\barracks_planes.json `
  --planes-dir scans\processed\barracks_planes `
  --report scans\processed\barracks_cloud_dimension_candidates.json `
  --overwrite-report
```
(`scans/processed/*` is gitignored — this file must be regenerated
locally; it is not committed.)

## 13. Manual browser verification performed this session

| Check | Result |
|---|---|
| Real `barracks_cloud` scan loads (dev server) | Pass |
| Toggle disabled before a report loads, enabled once it does | Pass |
| Toggle ON: 3 candidates render (spheres + cylinders + labels), evidence panel shows exact values matching the CLI's own output (2.45854 / 2.88529 / 5.74428) | Pass |
| Toggle OFF: overlay and evidence panel both disappear, nothing rebuilt | Pass |
| Manual point-to-point picking/measurement still works, unaffected by the overlay or its toggle state | Pass -- red/blue markers, yellow segment, correct distance (2.61384) |
| Switching to `barracks_unassigned` (no report generated for it) | Pass -- toggle disables, evidence panel shows "No dimension-candidate report is available for scan 'barracks_unassigned'", nothing else on the page breaks |
| Production build (`npm run preview`), same toggle-on check against real data | Pass -- identical rendering and evidence values |
| Browser console | Clean (no errors) in every check above |

Not yet exercised manually: the 409-stale-report path against the real
website (automated tests cover it directly; no real plane artifact was
intentionally staled during this session to avoid touching generated
data unnecessarily); a scan whose candidate set triggers an
endpoint-support warning or rejection (real barracks data did not
produce one -- see section 8).

**Project owner's own manual acceptance test: completed and approved**
(see section 17 for the follow-up UI fix the review prompted, and
section 15 for the resulting push).

## 14. Known limitations

1. **Real-data rejection coverage is incomplete.** The real barracks
   scan only ever exercises the "not parallel enough" rejection path
   (section 8); overlap-fraction, support-fraction, degenerate-separation,
   and endpoint-support rejections are only verified against synthetic
   fixtures (Stage 6A's 25 tests). A scan with more complex or
   irregular geometry may behave differently in practice.
2. **The 2D overlap check is an axis-aligned-bounding-box approximation
   in each pair's own tangent plane**, not a true polygon intersection
   (approved scope: NumPy-only, no new dependency). Two L-shaped or
   otherwise irregular coplanar patches whose bounding boxes overlap
   without their real points corresponding would currently be
   under-rejected by overlap alone -- the endpoint-support check
   (warning/rejection fractions) is the approved mitigation for this,
   not a proof of correctness.
3. **Every exploratory threshold (section 9) was chosen for this one
   scan and these exact Virgin 3 plane outputs.** They are not tuned
   or validated against any other scan, and are not claimed to
   generalize.
4. **No AI/semantic classification of which candidate is "a wall" vs.
   "a room width" vs. something else** -- this milestone is
   conventional geometry only, exactly as scoped. A plane pair is
   reported as a geometric fact (separation, angle, overlap, support),
   never labeled as a kind of physical dimension.
5. **The pre-existing Virgin 2 `total_points_removed_across_stages`
   counting bug is untouched**, per explicit instruction.
6. Coordinate units remain "unverified" everywhere, as in every prior
   milestone -- nothing in this milestone changes that.

## 15. Git status

**Pushed to `origin/main` at commit
`83da608bc4b423c0e14b2dee5295673cc0ca3d1b`.** Fetched immediately
before and after pushing: `merge-base main origin/main` equaled
`origin/main`'s own pre-push commit both times (a pure fast-forward,
`03cc597..83da608`, no divergence, no force-push needed); `git status`
reports local `main` up to date with `origin/main` post-push. Eight
commits this milestone:

```
83da608 docs: Add post-review UI fix addendum to Virgin 6 handoff
0db057f Virgin 6 UI fix: candidate selector, collapsible evidence, readable labels
ce885f1 docs: Add Virgin 6 handoff (not yet pushed, pending manual acceptance)
17aa13f Virgin 6 Stage 6E: Website dimension-candidate overlay
54601b5 Virgin 6 Stage 6D: Flask dimension-candidates route with staleness rejection
68e57b7 Virgin 6 Stage 6C: cli_detect_dimensions.py
3d860c7 Virgin 6 Stage 6B: Dimension-candidate JSON report with SHA-256 provenance
aa1144d Virgin 6 Stage 6A: Plane-pair dimension-candidate geometry engine
03cc597 docs: Finalize Virgin 5 handoff with post-push sync status   <- Virgin 5's last commit, unchanged
```

`git status` reports a clean working tree. Verified before pushing: no
commit in this milestone touches `.venv`, commits `node_modules/`/
`dist/`, contains a secret/credential, or modifies an original scan or
previously-generated processed file (`git ls-files` shows nothing under
`.venv`, `node_modules`, any `dist/`, `scans/original/`, or
`scans/processed/` beyond the pre-existing `.gitkeep` placeholders) --
the one new real-data artifact
(`scans/processed/barracks_cloud_dimension_candidates.json`) stays
gitignored like every other processed-scan output, generated locally by
Stage 6C's CLI, not hand-edited, not tracked.

**Virgin 7 has not been started.**

## 16. Proposed next milestone (not started, for discussion only)

Candidates for a future Virgin 7, now that this milestone is accepted
and pushed:
- Broaden real-data rejection-path coverage with additional real scans
  (section 14, item 1), or a deliberately irregular synthetic scan.
- A true polygon-intersection overlap check (would need a new
  dependency -- requires separate approval per CLAUDE.md).
- AI-assisted semantic labeling of accepted candidates (wall/floor/
  door/window), strictly additive to this milestone's geometry, never
  replacing it (CLAUDE.md section 5).
- Dimensional-deviation reporting against reference design dimensions,
  once a real reference specification is available (CLAUDE.md section 7
  -- explicitly: never invent reference dimensions).
