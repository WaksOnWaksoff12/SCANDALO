# SCANDALO — Aspire → GTX Desktop Scan Restoration Requirements

**Status: documentation only. No files have been copied, and no fake or
placeholder scan data has been created.** `scans/original/` and
`scans/processed/` on this machine (`AZRAEL`, the GTX desktop) contain
only their tracked `.gitkeep` placeholders — re-verified this session
via a recursive filesystem search, not assumed from memory.

## 0. Why these files exist only on the Aspire

Per `docs/virgin1_handoff.md` through `docs/virgin6_handoff.md`, all
real-scan processing to date (Virgin 1–6) was run on a different
machine ("the Aspire" laptop, `.venv312`), not on this GTX desktop.
Every real-data file those milestones describe is explicitly listed in
`.gitignore` and was never committed — by design, per CLAUDE.md §9/§11
("preserve original scans and research data" outside git). That design
is working as intended; it also means this machine has genuinely never
held any of these files, and the website here had never actually run
against real data — confirmed at the start of this session's audit,
before any of this session's own work began: no process was listening
on ports 5173/5000, and no node/python process was running on this
machine at all. (This machine now does run Python and Node during this
session's own test/build steps — that is this session's own activity,
not evidence against the finding above.)

## 1. Files to copy, by priority

### Required for the website to show real data again

| File | Source milestone | Why required |
|---|---|---|
| `scans/processed/barracks_cloud.ply` | Virgin 2 (~7.2 MiB, 156,228 points) | The scan `backend/web/scan_registry.py` serves and the website measures; without it there is nothing to view |
| `scans/processed/barracks_cloud_dimension_candidates.json` | Virgin 6 | What `backend/web/dimension_routes.py` reads for the "Dimension candidates" overlay. Missing it doesn't crash anything — the overlay just has nothing to show — but it's needed to see Virgin 6's actual feature working |

### Needed to select/compare the second scan Virgin 6 tested with

| File | Source milestone |
|---|---|
| `scans/processed/barracks_unassigned.ply` | Virgin 3 — the plane-detection remainder, also a valid top-level `.ply` the registry can serve |

### Not served to the website directly, but needed for full local reproducibility / regenerating anything

`scan_registry.py` only ever serves top-level `*.ply` files directly
inside `scans/processed/` — subdirectories (like `barracks_planes/`)
are deliberately unreachable through the web API. These are still
worth restoring so any Virgin 2–6 CLI can be re-run here if needed:

| File / directory | Source milestone |
|---|---|
| `scans/original/JOHN RICK BARRACKS.obj` | Virgin 1 (the real scan export) |
| `scans/original/JOHN RICK BARRACKS.mtl` | Virgin 1 |
| `scans/original/JOHN RICK BARRACKS.jpg` | Virgin 1 (texture atlas — **not** per-frame camera images; see `docs/virgin7_dataset_protocol.md` §0) |
| `scans/original/barracks_inspection.json` | Virgin 1 |
| `scans/processed/barracks_preprocessing_report.json` | Virgin 2 |
| `scans/processed/barracks_planes.json` | Virgin 3 |
| `scans/processed/barracks_planes/plane_00.ply` … `plane_05.ply` | Virgin 3 |
| `scans/processed/barracks_measurement_observed.json` | Virgin 4 |
| `scans/processed/barracks_measurement_nearest.json` | Virgin 4 |
| `scans/processed/barracks_measurement_projected.json` | Virgin 4 |

## 2. How to verify a correct copy

Compute a SHA-256 of each file on the Aspire and again here after
copying (the same technique Virgin 1 used for the original export);
they must match exactly. A partial or corrupted copy is the realistic
failure mode for a manual file transfer, not a software bug, so this
check matters:

```powershell
Get-FileHash "scans\processed\barracks_cloud.ply" -Algorithm SHA256
```

After copying and verifying, re-run the full Python suite — the 25
currently-skipped real-scan tests are expected to execute (not remain
skipped) once these files are present.

## 3. Transfer method

Not something this session can perform — there is no network path from
here to the Aspire available to these tools. Any ordinary method works
(USB/external drive, a LAN file share, or a cloud upload/download);
whichever is chosen, the files must land under `scans/original/` and
`scans/processed/` **and stay gitignored** — they must never be
committed, per CLAUDE.md and every prior Virgin milestone's standing
rule.
