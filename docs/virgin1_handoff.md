# SCANDALO — Virgin 1 Handoff

Read alongside `CLAUDE.md` (master project instructions). This document
covers only what CLAUDE.md does not already state: the current state of
the code, what was decided along the way, and what is left.

## 1. Completed milestone

**Virgin 1 — Scan Inspection Foundation: complete.**

A command-line tool that loads a real RTAB-Map scan export (or a
synthetic/other supported file), inspects its geometric properties,
computes bounding-box extents, reports attribute presence (normals,
colors, UVs, texture/material), writes a structured JSON report, and
displays the reconstruction in an interactive Open3D viewer with correct
textures. It is a scan inspection system — not a measurement tool, not an
AI recognition system, not the digital-twin website. Those are explicitly
out of scope for this milestone (see CLAUDE.md's roadmap).

## 2. Modules implemented

All under `backend/geometry/` and `backend/`:

| Module | Responsibility |
|---|---|
| `scan_loader.py` | `load_scan(path)` — loads `.obj` (mesh), `.pcd` (point cloud), `.ply` (mesh or point cloud, classified from the file's own header — see §9). Validates existence/non-empty/supported extension; raises `ScanLoadError` on anything it can't confidently load. |
| `scan_inspector.py` | `inspect_scan(loaded)` — takes a `LoadedScan`, returns a `ScanInspectionResult`: counts, attribute presence, bounding box (`None` if geometry is empty), consistency warnings, and fixed engineering notes (units unverified, bbox ≠ validated dimension). Never mutates the geometry it inspects. |
| `report.py` | `write_report(result, destination, overwrite=False)` — serializes a `ScanInspectionResult` to a human-readable JSON file. Refuses to overwrite an existing file unless told to, refuses to target the original scan file, creates missing destination directories. |
| `cli_inspect.py` | Command-line entry point: `python backend/cli_inspect.py <path> [--report PATH [--overwrite-report]] [--visualize]`. Also contains `prepare_mesh_for_visualization()` — see §6 for why this exists. |

Tests mirror this 1:1 in `backend/tests/`: `test_scan_loader.py`,
`test_scan_inspector.py`, `test_report.py`, `test_cli_inspect.py`. All use
`unittest` (stdlib only, per project decision — see §9). Each module's
test file includes one integration test against the real scan that
`@unittest.skipUnless`s itself when the file isn't present locally.

`backend/main.py` is still empty — no entry point has been built there;
`cli_inspect.py` is the current entry point for Virgin 1.
`backend/ai/`, `backend/measurements/`, and `website/` are still empty
placeholders for later milestones.

## 3. Current repository structure

```
SCANDALO/
├── .venv/ or .venv312/        (not committed; name differs per machine)
├── backend/
│   ├── main.py                 empty — not yet an entry point
│   ├── cli_inspect.py          CLI: load -> inspect -> report -> visualize
│   ├── test_open3d.py          original Phase-0 smoke test (untouched)
│   ├── ai/                     empty — Phase 3
│   ├── geometry/
│   │   ├── __init__.py
│   │   ├── scan_loader.py
│   │   ├── scan_inspector.py
│   │   └── report.py
│   ├── measurements/            empty — Phase 4
│   └── tests/
│       ├── __init__.py
│       ├── test_scan_loader.py
│       ├── test_scan_inspector.py
│       ├── test_report.py
│       └── test_cli_inspect.py
├── datasets/                   empty placeholder
├── docs/
│   └── virgin1_handoff.md      this file
├── scans/
│   ├── original/                .gitkeep tracked; real scan files git-ignored
│   │   └── JOHN RICK BARRACKS.{obj,mtl,jpg}   (local only, not in git)
│   └── processed/                .gitkeep tracked; generated output git-ignored
│       └── barracks_inspection.json           (local only, not in git)
├── website/                     empty placeholder — Phase 5
├── requirements.txt             open3d==0.20.0, numpy==2.5.5
├── requirements-gtx-snapshot.txt  full pip-freeze reference from the GTX machine
├── .gitignore
├── README.md                    rewritten this session: usage, tests, scope, limitations
└── CLAUDE.md
```

**Important for a fresh checkout:** `scans/original/` and
`scans/processed/` come back empty except for `.gitkeep` — the real
JOHN RICK BARRACKS files and any generated report are **not** in git (by
design; see §9). To work with the real scan on a new machine, re-extract
it from the source ZIP into `scans/original/` yourself, keeping filenames
unchanged.

## 4. Python and Open3D versions

| Item | Value |
|---|---|
| Python | 3.12.10 |
| Open3D | 0.20.0 |
| NumPy | 2.5.5 |
| Virtual environment | `.venv312` on the Aspire laptop used this session; `.venv` is the name used elsewhere — both are gitignored, neither is assumed by name in any source file |
| GPU | CPU-only Open3D build assumed everywhere in `backend/`. (Aside: the Aspire's offscreen/Filament rendering path was found non-functional on its NVIDIA MX330 + Vulkan driver combo — see §6. This did not block anything, since the legacy renderer works and was kept.) |

## 5. Latest automated test results

```powershell
.venv312\Scripts\python.exe -m unittest discover -s backend/tests -t backend -v
```
**51/51 passed**, run immediately before writing this handoff. Breakdown:
14 loader, 14 inspector (incl. the texture-placeholder regression test),
8 report, 15 CLI (incl. 6 `prepare_mesh_for_visualization` regression
tests). No known flaky tests. No skips on this machine (real-scan file is
present locally); on a fresh checkout without the real scan, 3 of these
51 will `skip` instead of running (one per module's real-scan
integration test), and the rest still pass.

## 6. Known bugs and unresolved limitations

1. **Vertex count discrepancy (open, investigated, not a correctness
   blocker).** Raw OBJ: 100,020 `v` lines. Open3D loads: 97,451 vertices
   (triangles match exactly: 140,650). Ruled out as explanations:
   duplicate-coordinate merging (all 100,020 raw positions are distinct),
   truncation at the highest face-referenced index (97,534), compaction
   to only face-referenced indices (73,291), and index-pair/triple
   deduplication by (position+normal) or (position+normal+UV) — 73,291
   and 421,950 respectively, neither matches. The exact mechanism inside
   Open3D's OBJ import path is unresolved. No evidence of lost surface
   coverage (triangle topology and bounding box are both internally
   consistent). **If a future milestone needs exact vertex-level
   provenance (e.g. mapping a measurement back to a specific raw OBJ
   line), this needs real investigation — don't assume 1:1 mapping
   between raw file vertices and `mesh.vertices`.**
2. **Open3D's legacy visualizer only samples `mesh.textures[0]`.** This
   was the texture bug fixed this session (see §9) — flagging again here
   because if Virgin 2+ touches visualization again, this constraint
   still applies to anything using `o3d.visualization.draw_geometries`/
   `Visualizer`.
3. **Open3D's new Filament-based rendering API
   (`o3d.visualization.rendering.OffscreenRenderer`, and likely
   `o3d.visualization.draw()`) could not be verified at all on this
   machine** — even a trivial untextured box rendered fully black
   off-screen, with Vulkan/NVIDIA MX330 selected as the backend. Not used
   anywhere in the codebase as a result. If a future milestone wants a
   modern/textured-PBR viewer or an actual offscreen-rendering pipeline
   (e.g. for automated visual regression tests or thumbnail generation),
   this needs to be re-investigated on whatever machine will run it —
   don't assume it works just because the package imports cleanly.
4. **`has_texture_or_material` cannot detect a material-only (no image)
   `.mtl`** — Open3D's legacy Python API doesn't expose non-texture
   material properties (`Ka`/`Kd`/`Ks` color values without a `map_Kd`)
   in a queryable way from outside. This field is really "has a texture
   image," not "has any material data."
5. **Coordinate units are never assumed** — every report always says
   `"unverified"`. No part of the codebase assumes meters. This is a
   deliberate, permanent constraint (CLAUDE.md §8), not a TODO.
6. **PLY classification requires a well-formed ASCII header** up to
   `end_header`. A non-standard or corrupted header is rejected outright
   rather than guessed at.
7. `--visualize` end-to-end correctness is **not** exercised by automated
   tests beyond confirming the code path is reached (the actual Open3D
   call is mocked in tests). The one real visual check (user, manual,
   this session) confirmed the real scan now renders with correct
   textures — see commit `44e8816`.

No other known bugs. All prior-checkpoint findings (texture
false-positive on untextured OBJ round-trips) are fixed and
regression-tested.

## 7. Latest Git commit and sync status

```
44e8816  Virgin 1: Complete scan inspection and textured visualization
```
Pushed to `origin/main`. At last check, `main` and `origin/main` point to
the same commit (clean fast-forward push, no force, no conflicts). Working
tree is otherwise clean except for the always-ignored `scans/` contents
and `__pycache__`/venv directories.

Commit history for this milestone:
```
44e8816 Virgin 1: Complete scan inspection and textured visualization
6efd94b Virgin 1: Implement and test 3D scan loader
5327f0e Ignore Aspire Python virtual environment
67747b9 Prepare SCANDALO for Aspire development
```

This handoff document itself (`docs/virgin1_handoff.md`) was written
after `44e8816` and committed separately, in its own commit
(`docs: Add Virgin 1 development handoff`), once approved. It contains no
new functionality — documentation only.

## 8. Next proposed milestone

Per CLAUDE.md's roadmap, **Phase 2 — Advanced geometry processing** is
next: point-cloud cleaning, downsampling, outlier removal, plane
detection, wall/floor identification, geometric segmentation, surface
extraction. This is a reasonable "Virgin 2" scope, but the project owner
should confirm the exact Virgin 2 boundary before work starts — past
milestones in this project have been scoped explicitly and narrowly (see
§9), and Phase 2 as written in CLAUDE.md is broad enough that it likely
needs its own sub-staged breakdown (e.g. cleaning/downsampling first,
plane detection second, wall/floor identification third) rather than
being implemented as one block.

**Do not start this without the project owner's explicit go-ahead and a
scoped plan**, consistent with how Virgin 1 itself was run (planning
report → approval → staged implementation → checkpoint approvals →
commit approval).

## 9. Architectural decisions not already in CLAUDE.md

- **Scan data lives on disk, outside git, by design.** `scans/original/`
  and `scans/processed/` are tracked only via `.gitkeep`; `.gitignore`
  excludes everything else in both folders (`scans/original/*` /
  `scans/processed/*` with `!.gitkeep` exceptions). This was an explicit
  decision this session, distinct from the original README's (incorrect)
  claim that `scans/original/` was git-tracked — that claim has been
  corrected in the current README.
- **PLY mesh-vs-point-cloud classification is done by parsing the PLY
  header directly** (looking for a non-empty `element face` declaration),
  not by trying `read_point_cloud()` first. A PLY mesh also has a vertex
  element, so a naive point-cloud-first load would succeed and silently
  discard face/topology data. This was a correction requested explicitly
  during planning, not a default Open3D behavior to rely on.
- **Tests use `unittest` from the standard library, not `pytest`** — an
  explicit project decision to avoid adding a dependency, confirmed by
  the project owner. If a future milestone wants `pytest` (e.g. for
  fixtures/parametrization as the test suite grows), that needs to be
  proposed with a stated benefit and approved first, per CLAUDE.md's
  dependency rule.
- **`inspect_scan()` never mutates the geometry it inspects** — no
  `compute_vertex_normals()`, no recentring/scaling/simplification. This
  is enforced by dedicated preservation tests, not just a comment. Any
  future module that touches loaded geometry (e.g. a Phase 2 cleaning
  step) needs to either work on an explicit copy or be clearly documented
  as a geometry-mutating step, so the "never modify original scan data"
  rule (CLAUDE.md §8) stays auditable at the module level, not just "the
  file on disk is safe."
- **Visualization never touches the geometry used for inspection/
  reporting.** `prepare_mesh_for_visualization()` in `cli_inspect.py`
  returns a deep copy when it needs to reindex textures, and returns the
  same object unchanged otherwise. This keeps the "preserve original
  scan geometry" guarantee intact even though visualization display
  settings (texture slot ordering) differ from what the file's raw
  material indices literally say.
- **JSON reports are grouped (`metadata` / `counts` / `attributes` /
  `bounding_box` / `coordinate_units` / `warnings` / `notes`)** rather
  than a flat dict, for human readability — this is a convention a future
  `report.py` change should preserve rather than flatten, since nothing
  currently parses these reports back programmatically (no schema
  contract exists yet to break, but keep the shape stable regardless).
- **CLI exit codes are a small fixed contract:** `0` success, `1` load
  failure, `2` report-write failure, `2` also for argparse's own
  usage errors (its default). If a future milestone adds more CLI
  failure modes, keep assigning deliberate distinct codes rather than
  reusing `1` for everything.
