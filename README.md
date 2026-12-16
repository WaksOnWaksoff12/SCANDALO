# SCANDALO

3D scanning, geometric measurement, and AI-assisted digital twin system for prefabricated building structures, built on [Open3D](https://www.open3d.org/).

> **Status: Virgin 1 complete.** A scan inspection foundation: load an RTAB-Map-exported OBJ/PLY/PCD scan, inspect its geometric properties, compute bounding-box extents, and generate a structured JSON report, all from a command-line interface. See [Virgin 1 scope](#virgin-1-scope) below for exactly what this does and does not do.

## Project structure

```
SCANDALO/
├── .venv/ or .venv312/    Python virtual environment (not committed; name varies by machine)
├── backend/               Python backend
│   ├── main.py            Entry point (currently empty)
│   ├── cli_inspect.py     Command-line scan inspection tool
│   ├── ai/                AI / ML components (not started — later milestone)
│   ├── geometry/          Point-cloud and mesh processing
│   │   ├── scan_loader.py     Load OBJ/PLY/PCD as a mesh or point cloud
│   │   ├── scan_inspector.py  Inspect geometry properties and bounds
│   │   └── report.py          Write inspection results to a JSON report
│   ├── measurements/      Measurement extraction (not started — later milestone)
│   └── tests/             Automated tests (unittest)
├── datasets/              Datasets for development and evaluation
├── docs/                  Project documentation
├── scans/
│   ├── original/          Raw input scans (source data — never modified; excluded from git)
│   └── processed/         Generated outputs (excluded from git; can be regenerated)
├── website/               Web front end (not started — later milestone)
├── requirements.txt       Direct Python dependencies
└── README.md
```

## Python environment

| Item | Value |
|---|---|
| Python | 3.12.10 |
| Virtual environment | `.venv/` or `.venv312/` in the project root — the name differs between development machines; use whichever exists in your checkout |
| Direct dependencies | `open3d` 0.20.0, `numpy` 2.5.5 (see `requirements.txt`) |

`requirements.txt` lists only the packages the project uses directly. Open3D brings in its own dependencies (Flask, Dash, Plotly, ipywidgets and others), which pip installs automatically.

The installed Open3D build runs on the CPU only; CUDA acceleration is not assumed to be available. All commands below are run from the project root, whatever that path is on your machine — nothing in this project depends on a specific drive letter or folder name.

The examples below use `.venv312`; substitute `.venv` if that's the name of your environment folder.

### Activating the virtual environment

**PowerShell**
```powershell
.\.venv312\Scripts\Activate.ps1
```
If PowerShell reports that running scripts is disabled, allow it for the current window only and try again:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv312\Scripts\Activate.ps1
```

**Command Prompt (cmd.exe)**
```bat
.venv312\Scripts\activate.bat
```

**Git Bash**
```bash
source .venv312/Scripts/activate
```

When active, the prompt starts with the environment name and `python` / `pip` refer to it. Run `deactivate` to leave it.

### Using the environment without activating

Call the environment's interpreter directly:
```powershell
.\.venv312\Scripts\python.exe -c "import open3d; print(open3d.__version__)"
```

> **Note:** On Windows, a plain `python` command outside the venv may resolve to the Microsoft Store shortcut (`...\WindowsApps\python.exe`) rather than the project's Python. Activate the venv or use `.venv312\Scripts\python.exe` explicitly.

### Recreating the environment

If the virtual environment folder is lost or you are setting up on another machine, use a Python 3.12 interpreter:
```powershell
<path-to-python-3.12>\python.exe -m venv .venv312
.\.venv312\Scripts\python.exe -m pip install -r requirements.txt
```

## Data handling

- `scans/original/` holds the source scans. **Only a `.gitkeep` placeholder is tracked in git — the actual scan files (OBJ/PLY/PCD/MTL/JPG/etc.) are excluded** via `.gitignore`, because they are private source data, not code. Treat anything you put there as read-only; nothing in this project writes to it.
- `scans/processed/` is excluded from git the same way (placeholder only) because everything in it is generated output (e.g. JSON inspection reports). Processing code creates this folder if it's missing.
- To work with a real scan locally, place its exported files (e.g. an RTAB-Map OBJ + MTL + JPG) directly in `scans/original/` yourself — they will not come from a fresh `git clone`.

## Virgin 1 scope

Virgin 1 is a **scan inspection foundation** — it is not yet a measurement tool or an AI recognition system.

**What it does:**
- Loads a single scan file: `.obj` (triangle mesh), `.ply` (mesh or point cloud, classified from the file's own header), or `.pcd` (point cloud).
- Reports vertex/triangle or point counts, and whether normals, colors, UV coordinates, and texture/material data are present.
- Computes an axis-aligned bounding box (min/max/extent) — always labeled as an unvalidated raw geometric measurement, and coordinate units are always reported as `"unverified"`.
- Flags internal inconsistencies (e.g. mismatched attribute array lengths, a mesh with vertices but no faces).
- Writes a structured JSON report, and can display the loaded geometry in an interactive Open3D viewer window.
- Never modifies the original scan file it loads.

**What it explicitly does NOT do (later milestones):** point-cloud cleaning or denoising, plane segmentation, automatic wall/floor/door/window recognition, AI-based component classification, the intelligent measurement ruler, dimensional-deviation analysis against a reference design, or the digital-twin website.

## Command-line usage

```powershell
.venv312\Scripts\python.exe backend\cli_inspect.py "scans\original\JOHN RICK BARRACKS.obj"
```

Add a JSON report (fails if the file already exists, unless `--overwrite-report` is given):
```powershell
.venv312\Scripts\python.exe backend\cli_inspect.py "scans\original\JOHN RICK BARRACKS.obj" --report "scans\processed\barracks_inspection.json"
```

Add an interactive 3D viewer window (opens a GUI window; close it to let the program exit):
```powershell
.venv312\Scripts\python.exe backend\cli_inspect.py "scans\original\JOHN RICK BARRACKS.obj" --visualize
```

Exit codes: `0` success, `1` the scan could not be loaded, `2` the report could not be written. No visualization window opens unless `--visualize` is passed.

## Running the automated tests

```powershell
.venv312\Scripts\python.exe -m unittest discover -s backend/tests -t backend -v
```

All tests use synthetic, in-code geometry and pass on a fresh checkout with no scan data present. One test per module additionally validates against the real JOHN RICK BARRACKS export if it's present in `scans/original/`, and skips cleanly if it isn't.

## Known limitations (Virgin 1)

- **Coordinate units are never assumed.** RTAB-Map/ARKit exports are typically in meters, but this is not verified from the file itself, so every report marks units `"unverified"`.
- **A bounding-box extent is not a validated physical dimension** (e.g. a wall's width) — it is a raw measurement of the loaded point/vertex data only.
- **Open3D's OBJ vertex count can differ from the raw file's `v` line count.** On the real JOHN RICK BARRACKS export, the file has 100,020 raw `v` lines, but Open3D loads 97,451 vertices (triangle count matches exactly at 140,650). Investigation ruled out exact-duplicate-coordinate merging (all 100,020 raw positions are distinct), simple truncation to the highest face-referenced index (97,534), compaction to only face-referenced indices (73,291), and position+normal or position+normal+UV index-pair/triple deduplication (73,291 and 421,950 respectively — neither matches). None of these simple hypotheses explain the exact figure; the precise internal cause in Open3D's OBJ import path (likely in its underlying tinyobjloader-based parser) remains unresolved. The triangle topology and bounding box both check out as internally consistent, so there's no evidence of lost surface coverage — the discrepancy appears to be in vertex array bookkeeping, not geometry loss — but this is not proven.
- **PLY classification depends on the file's own header being well-formed ASCII** up to `end_header`. A binary-payload PLY with a corrupted or non-standard header will be rejected rather than guessed at.
- **Visualization (`--visualize`) is not covered by automated tests beyond confirming the code path is reached** (the actual Open3D call is mocked out in tests, since a real GUI window would block CI). Whether the real JOHN RICK BARRACKS mesh visually renders a correctly-shaped barracks has not been confirmed — this requires a human to run the command and look. See the final report for the exact command.
- **Open3D's legacy Python API does not expose non-texture material properties** (e.g. ambient/diffuse color values from an `.mtl` without an image). `has_texture_or_material` reflects only whether an actual texture image is present, not whether a material definition without an image exists.
- No GPU/CUDA acceleration is used or assumed; everything here is small enough to run on CPU.
