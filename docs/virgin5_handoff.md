# SCANDALO — Virgin 5 Handoff

Read alongside `CLAUDE.md` (master project instructions) and
`docs/virgin1_handoff.md` through `docs/virgin4_handoff.md`. This
document covers only what those four do not already state: Virgin 5's
scope, what was built, the test/verification results, and what is left.

## 1. Completed milestone

**Virgin 5 — Interactive 3D Website and Measurement Viewer: complete, in
six approved stages.**

| Stage | Scope |
|---|---|
| 5A | Flask backend skeleton and secure processed-scan serving |
| 5B | Vite/Three.js viewer displaying real PLY geometry with OrbitControls |
| 5C | Mouse-based real-point selection with stable point-index provenance |
| 5D | Measurement API integrating the existing Python measurement engine |
| 5E | Interactive point-to-point measurement UI and readable HTML labels |
| 5F | Scan selection, loading/error states, navigation polish, documentation |

This is the first implementation of CLAUDE.md's Phase 5 ("3D digital
twin and website"): a from-scratch, purpose-built interactive viewer,
explicitly **not** a continuation of the Open3D legacy viewer Virgin 4
used only as a debugging preview (Virgin 4's handoff section 7/10). It
does **not** implement AI recognition or automatic dimension inference
(CLAUDE.md Phase 3, still out of scope), and it does **not** expose
plane-snapping through the website (see section 4's measurement-route
entry) -- `cli_measure.py`'s own `--snap-*` flags are unaffected and
still fully functional.

Each stage was implemented, tested (automated where the approved scope
calls for it, manually verified in the browser otherwise), and committed
as its own local checkpoint, with the full Python regression suite
re-run before each. **All seven Virgin 5 commits are local only, not yet
pushed to `origin/main`, per the explicit instruction to await review
first** (section 10).

## 2. Architecture

```
Browser (Three.js, Vite)  <--HTTP-->  Flask backend (backend/web/)  -->  geometry/, measurements/ (Virgin 1-4, unmodified)
     PLYLoader (raw .ply bytes)            serves scans/processed/*.ply, read-only
     OrbitControls                         orchestrates measurement_point / distance_measurement /
     Raycaster (point picking)              measurement_quality / measurement_report -- never
     CSS2DRenderer (HTML labels)            reimplements their math
```

Key properties, each a direct answer to one of the approved engineering
requirements:

- **Zero coordinate transforms anywhere in the pipeline.** Three.js's
  `PLYLoader` reads each point's X/Y/Z verbatim; no axis remap, no
  re-centering, no claim about which axis is "up" is ever applied to the
  loaded geometry. Camera position/target is computed from a read-only
  bounding box and used only to aim the camera (`viewer.js`'s module
  docstring states this explicitly).
- **All measurement math stays in Python.** The frontend sends only two
  point indices to `POST /api/scans/<name>/measure`; the backend calls
  the exact same `measurements/` functions `cli_measure.py` already
  calls, and the frontend only displays whatever JSON comes back. No
  distance, delta, or quality computation is duplicated in JavaScript.
- **Index-provenance is empirically verified, not assumed** (section 6) --
  Three.js's `PLYLoader` and Open3D's `read_point_cloud` read the same
  file in the same vertex order.
- **Server is localhost-only.** `backend/server.py` hardcodes
  `host="127.0.0.1"` with no `--host` flag at all.

## 3. New Python dependency

**Flask 3.1.3**, now a direct dependency (`requirements.txt`) rather
than only a transitive one via Dash (which was already present before
Virgin 5). No other new Python package. No new pip install was required
on this machine -- Flask 3.1.3 was already installed.

## 4. New backend modules (`backend/web/`, `backend/server.py`)

| Module | Responsibility |
|---|---|
| `web/scan_registry.py` | The single allowlist boundary for every scan file this API can ever serve. Identifies a scan only by a short *name* (`validate_scan_name`: letters/digits/underscore/hyphen only, no path metacharacters at all); `resolve_scan_path` builds the candidate path itself and requires its *resolved* (symlink-followed) parent directory to be exactly the resolved `scans/processed/` root -- rejecting path traversal and symlink escapes by construction, not by pattern-matching the input string. Only top-level `*.ply` files are ever reachable; Virgin 3's `barracks_planes/` subdirectory is deliberately unreachable through this API. |
| `web/scan_routes.py` | `GET /api/health`, `GET /api/scans` (lists servable scans + sizes), `GET /api/scans/<name>/ply` (streams the raw file). |
| `web/measurement_routes.py` | `POST /api/scans/<name>/measure` -- loads the scan via `geometry.scan_loader.load_scan`, resolves two point indices via `measurements.measurement_point.point_from_cloud_index`, measures via `measure_point_to_point`, builds `measurement_quality`/`measurement_report` exactly as `cli_measure.py` does, and returns `MeasurementReport.to_dict()` unchanged. |
| `web/app.py` | Flask app factory: registers both blueprints; a small CORS allowlist (`http://127.0.0.1:5173` / `http://localhost:5173`, Vite's default dev origin) as defense in depth, since the intended workflow never crosses origins (see section 5); a JSON error handler so every 4xx/5xx is `{"error", "description"}`, not Flask's default HTML error page. |
| `backend/server.py` | Entry point. Hardcodes `127.0.0.1` -- no `--host` flag exists. `--debug` (off by default) enables Flask's reloader only, not a relaxed bind address. |

## 5. New frontend (`website/`)

A Vite project (npm, pinned versions, `package-lock.json` committed;
`node_modules/`/`dist/` gitignored). Runtime dependency is `three`
(0.187.0) only, installed locally -- no CDN script at runtime anywhere,
including `OrbitControls`, `PLYLoader`, and `CSS2DRenderer`, all loaded
from `node_modules/three/examples/jsm/`.

| File | Responsibility |
|---|---|
| `src/viewer.js` | The `ScanViewer` class: scene/camera/renderer setup, PLY loading (+ the Float64->Float32 downcast fix, section 7), camera-fit/reset-view, mouse picking wiring, A/B marker spheres, the measurement segment cylinder, and the CSS2D distance label. Owns every Three.js object's lifecycle (`dispose()` removes pointer listeners, markers, the segment/label, and both renderers' DOM nodes). |
| `src/api.js` | `fetch` wrappers only: `listScans`, `fetchScanArrayBuffer`, `measureScan`. No geometry parsing, no coordinate math. |
| `src/picking.js` | `pickingThresholdFor` (pure, unit-tested: the raycast hit-distance threshold as a fraction of the cloud's own bounding-box diagonal, since coordinate scale is unverified/arbitrary) + `resolvePickedIndex` (thin Three.js raycast-to-index glue). |
| `src/pickDecision.js` | `wasClick` (pure, unit-tested): distinguishes a real click from a camera-orbit drag by pointer-movement distance. |
| `src/selectionState.js` | `nextSelectionState` (pure, unit-tested): the point A/B selection reducer -- first pick is A, second is B, re-picking A with B unset is a no-op, a pick after both are set starts fresh, and a null pick (nothing under the cursor) always leaves the state unchanged. |
| `src/labelFormat.js` | Pure, unit-tested formatting of a measurement API response into display text -- no computation. |
| `src/scanSelection.js` | `pickDefaultScan` (pure, unit-tested): which scan loads automatically on startup. |
| `src/main.js` | DOM wiring only: scan selector, status/selection panels, the measurement request-token race guard, loading/error states. Not unit-tested (DOM wiring, not pure logic) -- verified manually (section 8). |
| `vite.config.js` | Dev **and** preview servers both proxy `/api/*` to `127.0.0.1:5000`, so the browser never makes a cross-origin request in the normal workflow (the backend's CORS allowlist is defense in depth only). |

## 6. A real bug found and fixed: Float64 PLY attributes

`barracks_cloud.ply` (like every cloud `cli_preprocess.py` writes)
stores `double` (64-bit) `x/y/z/nx/ny/nz`. Three.js's `PLYLoader`
faithfully preserves that as a `Float64Array` attribute -- but WebGL
buffers only support 32-bit types, so uploading one throws
(`THREE.WebGLAttributes: Unsupported buffer data format`), confirmed
directly against this project's real scan output during Stage 5B's
first manual browser check, not a hypothetical. Fixed in
`viewer.js`'s `_downcastFloat64Attributes`: any `Float64Array` attribute
is downcast to `Float32Array` immediately after parsing, for
*rendering/picking only*. This is a precision reduction to ~7
significant decimal digits -- far finer than this cloud's own voxel
resolution (Virgin 2's 0.02-unit downsampling) -- and is **not** where
measurement precision comes from: Stage 5D's measurement endpoint
re-resolves a picked point's exact coordinate from the backend's own
double-precision Open3D load of the same file, by index. The downcast
geometry is display-only.

## 7. Index-provenance cross-check

The critical correctness question for a browser-side picker talking to
a Python backend by index: does index *N* mean the same point in both
systems? Verified empirically, not assumed, during Stage 5C:

1. Picked indices 53945 and 139588 in the browser (against
   `barracks_cloud.ply`), reading back (3.3660, 4.6474, 1.1781) and
   (3.1525, 1.0184, 1.6881) from the rendered (Float32) geometry.
2. Independently, in Python: `open3d.io.read_point_cloud(...).points[53945]`
   and `[139588]` returned `(3.36601828, 4.64741566, 1.17813748)` and
   `(3.15254932, 1.01840948, 1.68814578)` -- an exact match to the
   displayed precision.

This confirms Three.js's `PLYLoader` and Open3D's `read_point_cloud`
read the same file in the same vertex order, for this file. (Addendum,
section 11 item 1: this is a property of how both libraries read a PLY
file sequentially, not something either guarantees contractually --
flagged as a limitation, not re-verified for every possible PLY
variant.)

## 8. Automated test results

### Python (`backend/`)

```powershell
.venv312\Scripts\python.exe -m unittest discover -s backend/tests -t backend -v
```

**479/479 passed**, 1 skip, re-run after every stage (with the real scan
and Virgin 2/3/4 outputs present locally):

| Suite | Tests |
|---|---|
| Virgin 1-4 baseline | 431 |
| `test_scan_registry.py` + `test_scan_routes.py` (5A) | 36 |
| `test_measurement_routes.py` (5D) | 12 |
| **Total** | **479** |

The one skip (`test_rejects_symlink_escaping_processed_root`) is an
environment limitation, not a failure: creating a filesystem symlink is
not permitted in this session without elevated privileges/Developer
Mode, so that specific defense-in-depth check could not be exercised
end-to-end here -- the containment logic it would exercise is still
covered by the adjacent non-symlink traversal tests, and the code path
is unconditional (not feature-flagged on the test environment).

### Frontend (`website/`)

```powershell
npm test
```

**25/25 passed**, across 5 files -- every *pure* logic module listed in
section 5 (`scanSelection`, `selectionState`, `pickDecision`, `picking`'s
threshold function, `labelFormat`). Per the approved testing scope,
actual 3D rendering, picking, and camera behavior are **not** unit-tested
(no automated test opens a real WebGL context) -- they are verified
manually (section 9), the same precedent Virgin 4 set for `--visualize`.

### Production build

```powershell
npm run build    # succeeds: dist/index.html, dist/assets/*.css, dist/assets/*.js (~580 KB, ~145 KB gzipped)
npm run preview  # serves dist/ at 127.0.0.1:4173, proxying /api/* to the backend exactly like the dev server
```

`npm run build` succeeds (one informational warning about the bundle
exceeding 500 KB after minification, almost entirely Three.js itself --
noted in section 11, not fixed now). The production build was then
**manually exercised end-to-end** (not just compiled): point picking and
measurement against the real `barracks_cloud` scan through the
built/minified bundle produced the identical indices, markers,
segment, and distance as the dev-server version, with a clean console.

## 9. Manual browser verification performed this session

Documented here per the approved testing requirement ("document manual
browser acceptance checks"); the project owner's own manual testing
(per the explicit instruction not to declare browser interactions fully
validated otherwise) is still outstanding.

| Check | Result |
|---|---|
| Real scan renders (not mock/hardcoded geometry) | Pass -- recognizable barracks structure, both `barracks_cloud` and `barracks_unassigned` |
| Orbit / zoom / reset-view | Pass -- reset-view returns to the exact original framing |
| Click picks a real point, shows index + coordinate | Pass |
| A drag (camera orbit) does not register as a pick | Pass -- selection/markers unchanged across a drag gesture |
| An empty-space click is a no-op | Pass |
| A third click after A+B are both set starts a fresh selection, clearing old segment/label | Pass |
| Index-provenance cross-check (frontend vs. independent Open3D read) | Pass -- exact match (section 7) |
| Measurement auto-triggers once both points are selected | Pass |
| Measured distance matches an independent recomputation from the displayed coordinates | Pass (3.67088, cross-checked by hand) |
| Distance label stays readable and correctly placed after orbiting | Pass |
| Scan selector switches scans; measurement still works on the newly loaded scan | Pass |
| Production build (`npm run preview`), same checks | Pass |
| Browser console clean (no errors) after the Float64 fix | Pass, every check above |

Not yet exercised manually: a genuinely sparse/low-density scan's
picking-threshold behavior (only `barracks_cloud`/`barracks_unassigned`
were available this session -- see section 11 item 2); an actual
dropped/failed backend connection (the error-handling code path was
reviewed, not fault-injected).

**Project owner's own manual acceptance test, confirmed separately from
the checks above:** real `barracks_cloud` point cloud loads; point
selection shows real indices/coordinates; red/blue markers appear; a
yellow measurement line connects the selected points; the HTML
measurement label is clearly readable; the label's distance agrees with
the measurement panel; coordinate units are correctly marked unverified;
the measurement API returns HTTP 200. Approved to proceed to final
verification and push.

## 10. Git status

**Pushed to `origin/main` at commit `839cffa8c19aa915f848f5eae432fb1507b1ea8b`.**
Fetched immediately before and after pushing: zero divergence both times
(fast-forward push, not forced), and `git status` reports the local
branch up to date with `origin/main` post-push. Nine commits total for
this milestone:

```
839cffa docs: Add Virgin 5 development handoff
11b57bb Virgin 5: proxy /api in Vite's preview server too, not just dev
6bb8857 Virgin 5 Stage 5F: Scan selection, loading/error states, navigation polish
1ff6b04 Virgin 5 Stage 5E: Interactive point-to-point measurement UI with HTML labels
c902d14 Virgin 5 Stage 5D: Measurement API integrating existing Python logic
43c8b95 Virgin 5 Stage 5C: Mouse-based point selection with stable index provenance
79d3929 Virgin 5 Stage 5B: Vite/Three.js viewer displaying real PLY geometry
5784815 Virgin 5 Stage 5A: Flask backend skeleton and secure processed-scan serving
2481251 docs: Finalize Virgin 4 handoff with post-push sync status   <- Virgin 4's last commit, unchanged
```

`git status` reports a clean working tree before this document's own
commit. No commit in this milestone touches `.venv`, commits
`node_modules/`/`dist/`, contains a secret/credential, or modifies an
original scan file. `scans/`'s existing `.gitignore` rules were
sufficient; no change was needed there. Final pre-push re-verification:
Python 479/479 (1 skip), frontend 25/25, production build succeeded.

## 11. Known limitations

1. **Index-provenance (section 7) is empirically verified for this
   project's actual PLY output, not proven as a general guarantee of
   Three.js's `PLYLoader` and Open3D's reader for every possible PLY
   variant.** Both happen to read a PLY's vertex list sequentially with
   no reordering, which is why this holds here -- but this was checked,
   not assumed, and is worth re-checking if the pipeline ever starts
   producing PLY files a different way (e.g. a different writer).
2. **The raycast picking threshold (`picking.js`'s
   `pickingThresholdFor`) is a fixed fraction of the loaded cloud's
   bounding-box diagonal, tuned against `barracks_cloud.ply`'s own
   density (156,228 points).** A much sparser or much denser cloud may
   need a different fraction for picking to feel right; this was
   flagged as a risk in the approved architecture proposal and remains
   untested against any other density this session, since only this
   project's one real scan (processed two ways) was available.
3. **Plane-snapping is not exposed through the website**, by deliberate
   scope decision (section 1, `measurement_routes.py`'s own docstring) --
   not an oversight. `cli_measure.py`'s `--snap-*` flags are completely
   unaffected. Adding in-browser snapping would need its own
   allowlist/validation design for plane-report + plane-cloud file
   access (parallel to `scan_registry.py`, since those files live in a
   `scans/processed/` subdirectory this API deliberately keeps
   unreachable by scan name).
4. **CSS2DObject (the distance label) is not depth-tested against the
   WebGL scene** -- it always renders on top of the point cloud, even
   when its anchor point is, from the current camera angle, behind other
   geometry. This is the deliberate tradeoff that fixes every one of
   Virgin 4's documented label problems (invisible, buried, tilted --
   that handoff's section 7/8): guaranteed visibility, at the cost of
   never being occluded the way a "real" 3D object would be.
5. **No server-side caching of a loaded scan.** Every `/measure` request
   reloads the PLY from disk via Open3D. Acceptable at this project's
   current scale (this real scan loads and measures in well under a
   second), not optimized further since nothing indicated a need to.
6. **The production bundle is ~580 KB (~145 KB gzipped), almost
   entirely Three.js itself.** Vite's own build output flags this
   (chunks over 500 KB). Not addressed this session -- code-splitting
   or a lighter import strategy would be the next step if bundle size
   ever becomes a real problem, not before.
7. **The known Virgin 2 `total_points_removed_across_stages` reporting
   bug remains open and untouched**, exactly as instructed -- it lives
   only in `preprocessing_report.py`, which nothing in Virgin 5 imports
   or modifies.
8. **`barracks_cloud.ply`'s point order is not guaranteed stable across
   a future regeneration of the same named file**, discovered while
   writing this milestone's own tests: Virgin 2's uniform mesh sampler
   is not seeded, so re-running `cli_preprocess.py` with identical flags
   against the identical source OBJ can legitimately resample/reorder
   points differently (the same category of non-determinism Virgin 3's
   handoff already documents for RANSAC). A test that initially asserted
   a fixed historical distance value from an earlier handoff failed for
   exactly this reason, not because of a bug in Stage 5D's code -- it
   was corrected to compare against a fresh, independent read of the
   *current* file instead (see `test_measurement_routes.py`'s
   `TestMeasurementRouteRealScan` docstring). This is a pre-existing
   Virgin 2 characteristic, surfaced here, not introduced by Virgin 5.
9. All Virgin 1-4 limitations (vertex-count discrepancy, legacy-visualizer
   texture-slot quirk, Filament renderer unusable on this machine,
   unverified coordinate units, no scale calibration, RANSAC
   stochasticity, the open Virgin 2 reporting bug) remain unchanged and
   unrelated to Virgin 5's own code.

## 12. How to run it manually

```powershell
# Terminal 1, from the project root -- the backend API (127.0.0.1:5000)
.venv312\Scripts\python.exe backend\server.py

# Terminal 2, from website/ -- the dev server (127.0.0.1:5173, proxies /api/*)
npm run dev
```

Open `http://127.0.0.1:5173/`. Pick two points on the rendered scan;
the measurement (distance, units, warnings) appears automatically.
`website/README.md` covers the npm scripts and source layout in more
detail.

## 13. Proposed next milestone

Not proposed in this handoff by design -- per the explicit instruction,
Virgin 6 is not to begin, and this document stops at the engineering
report for the project owner's review.
