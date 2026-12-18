"""Virgin 5 web backend: a Flask API that serves processed scan data and
exposes the existing Virgin 1-4 geometry/measurement modules over HTTP for
the Three.js frontend in ``website/``.

Nothing in this package reimplements measurement or geometry math -- it
only loads, validates, and serves data that ``geometry/`` and
``measurements/`` already produce, and orchestrates calls into
``measurements/`` for the measurement endpoints (Stage 5D). Localhost-only
by design: this project's scan data is private research data, never
intended to be served beyond the project owner's own machine at this
stage (see ``server.py``).
"""
