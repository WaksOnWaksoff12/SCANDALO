# SCANDALO `datasets/` — YOLO dataset infrastructure (Virgin 7)

This directory holds the Virgin 7 dataset-foundation infrastructure for
future AI-assisted structural-component detection (CLAUDE.md Phase 3).
**No model has been trained. PyTorch and Ultralytics are not installed.
This directory currently contains no real imagery** — see
`docs/virgin7_dataset_protocol.md` for the full acquisition protocol and
`docs/virgin7_handoff.md` for the engineering report this milestone
produced.

## Layout

```
datasets/
├── README.md                this file (tracked)
├── classes.example.txt      template class list (tracked, not a real dataset's classes)
├── sessions/                 one subfolder per scanning session (gitignored content; .gitkeep tracked)
│   └── <session_id>/
│       ├── images/           raw RGB frames for this session
│       ├── labels/            YOLO .txt label files (same basename as each image)
│       └── session_meta.json  this session's SessionMetadata (see ai.session_tracking)
├── manifests/                 generated DatasetManifest JSON files (gitignored; .gitkeep tracked)
└── splits/                    generated SplitPlan JSON files (gitignored; .gitkeep tracked)
```

Per the project owner's explicit Virgin 7 decision, **every real file
under `sessions/`, `manifests/`, and `splits/` stays outside Git** —
only the `.gitkeep` placeholders (and this README/example file) are
tracked, exactly the same pattern `scans/original/` and
`scans/processed/` already use.

## The modules (`backend/ai/`)

| Module | Responsibility |
|---|---|
| `ai/dataset_manifest.py` | `DatasetImage`/`DatasetManifest` model; `validate_manifest()` checks every referenced image/label file exists and flags duplicate paths or duplicate image *content* (by SHA-256). |
| `ai/annotation_validation.py` | Parses and validates YOLO `.txt` label files: field count, numeric values, class-id range, box bounds, degenerate/duplicate boxes. Never invents or corrects a label. |
| `ai/session_tracking.py` | Groups a manifest's images by session; `SessionMetadata` records what raw source data (`.db`, RGB frames, depth, intrinsics, poses) is actually known to exist per session — each field is `True`/`False`/`None` ("not yet inspected"), never assumed. |
| `ai/dataset_split.py` | `plan_leakage_safe_split()` assigns whole *sessions* (never individual images) to train/val/test, deterministically, with explicit warnings when too few sessions exist for a safe split. |
| `ai/dataset_report.py` | Aggregates the above into one self-describing JSON report, carrying standing notes: no fabricated labels, no 3D-correspondence claim, no model-accuracy claim. |

## Running the validator

```powershell
.venv\Scripts\python.exe backend\cli_validate_dataset.py datasets\manifests\<name>.json `
  --classes datasets\classes.example.txt `
  --report datasets\manifests\<name>_validation_report.json
```

This checks structure and annotation syntax and plans a split — it
never trains anything and never downloads anything.

## Building a manifest

There is currently no automated manifest-generation CLI (not yet
authorized — it would need to decide how session folders map to image/
label entries, which depends on how raw RTAB-Map data actually ends up
organized once real data exists). For now, write a manifest JSON by
hand or with a small ad hoc script, in the shape:

```json
{
  "images": [
    {"image_path": "sessions/<session_id>/images/0001.jpg",
     "session_id": "<session_id>",
     "label_path": "sessions/<session_id>/labels/0001.txt"}
  ],
  "notes": "..."
}
```

`image_path`/`label_path` are relative to whatever `--dataset-root` you
pass the CLI (default: the manifest file's own parent directory).

## Class list format

`classes.example.txt` is a starting point drawn from CLAUDE.md section
5A, not a validated or final list — only add a class once it actually
appears in annotated real data. The `--classes` file format is plain
text, one class name per line; `cli_validate_dataset.py`'s loader does
**not** strip `#` comments or blank-line markup, so keep a real classes
file to bare class names only (copy `classes.example.txt` as-is, don't
annotate it).
