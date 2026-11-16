# SCANDALO

Python project for processing 3D scans and extracting geometric measurements from them, built on [Open3D](https://www.open3d.org/).

> **Status:** initial setup. The folder structure and Python environment are in place; no application logic has been written yet.

## Project structure

```
SCANDALO/
├── .venv/                 Python virtual environment (not committed)
├── backend/               Python backend
│   ├── main.py            Entry point (currently empty)
│   ├── ai/                AI / ML components
│   ├── geometry/          Point-cloud and mesh processing
│   ├── measurements/      Measurement extraction
│   └── tests/             Automated tests
├── datasets/              Datasets for development and evaluation
├── docs/                  Project documentation
├── scans/
│   ├── original/          Raw input scans (source data – never modified)
│   └── processed/         Generated outputs (not committed; can be regenerated)
├── website/               Web front end
├── requirements.txt       Direct Python dependencies
└── README.md
```

## Python environment

| Item | Value |
|---|---|
| Python | 3.12.10 |
| Virtual environment | `.venv/` in the project root |
| Direct dependencies | `open3d` 0.20.0, `numpy` 2.5.5 (see `requirements.txt`) |

`requirements.txt` lists only the packages the project uses directly. Open3D brings in its own dependencies (Flask, Dash, Plotly, ipywidgets and others), which pip installs automatically.

The installed Open3D build runs on the CPU only; CUDA acceleration is not available in this environment.

### Activating the virtual environment

Run these from the project root (`D:\SCANDALO`).

**PowerShell**
```powershell
.\.venv\Scripts\Activate.ps1
```
If PowerShell reports that running scripts is disabled, allow it for the current window only and try again:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

**Command Prompt (cmd.exe)**
```bat
.venv\Scripts\activate.bat
```

**Git Bash**
```bash
source .venv/Scripts/activate
```

When active, the prompt starts with `(.venv)` and `python` / `pip` refer to the environment. Run `deactivate` to leave it.

### Using the environment without activating

Call the environment's interpreter directly:
```powershell
.\.venv\Scripts\python.exe -c "import open3d; print(open3d.__version__)"
```

> **Note:** On Windows, a plain `python` command outside the venv may resolve to the Microsoft Store shortcut (`...\WindowsApps\python.exe`) rather than the project's Python. Activate the venv or use `.venv\Scripts\python.exe` explicitly.

### Recreating the environment

If `.venv/` is lost or you are setting up on another machine, use a Python 3.12 interpreter:
```powershell
<path-to-python-3.12>\python.exe -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Data handling

- `scans/original/` holds the source scans. They are tracked in git; treat them as read-only.
- `scans/processed/` is excluded from git because everything in it is generated. Because git does not track empty folders, a fresh clone will not contain this folder, so processing code should create it if it is missing.
