# SCANDALO website (Virgin 5)

A Three.js viewer for the point clouds `backend/cli_preprocess.py` writes
to `scans/processed/`, with point-to-point measurement backed by the
existing Python `measurements/` package (see `backend/web/`). Coordinate
units are unverified everywhere, same as the rest of this project
(CLAUDE.md section 8) -- nothing here claims a physical scale.

See `docs/virgin5_handoff.md` for the full architecture, test results,
and known limitations.

## Running it locally

Two servers, both bound to `127.0.0.1` only:

```powershell
# Terminal 1, from the project root -- the backend API
.venv312\Scripts\python.exe backend\server.py

# Terminal 2, from website/ -- the dev server (proxies /api/* to the backend)
npm run dev
```

Then open the URL `npm run dev` prints (`http://127.0.0.1:5173/` by
default).

## Scripts

```powershell
npm run dev       # start the Vite dev server
npm run build     # production build, into dist/
npm run preview   # serve the production build locally
npm test          # run the Vitest suite (pure-logic unit tests only --
                   # see docs/virgin5_handoff.md for what is instead
                   # verified by manual browser testing, and why)
```

## Layout

```
website/
  index.html         entry HTML (scan selector, reset-view button, status/selection panels)
  src/
    main.js          DOM wiring: scan loading, selection state, measurement flow
    viewer.js         Three.js scene: PLY loading, camera fit, picking, markers, segment/label
    api.js             fetch wrappers for the Flask backend
    picking.js         picking-threshold sizing (pure) + raycast-to-index resolution
    pickDecision.js     click-vs-drag detection (pure)
    selectionState.js   point A/B selection reducer (pure)
    labelFormat.js      measurement-response -> display-text formatting (pure)
    scanSelection.js    default-scan-on-startup selection (pure)
  tests/               Vitest specs for every "(pure)" module above
```
