"""Flask routes for listing and serving processed point-cloud scans.

Virgin 5, Stage 5A. Every filesystem-touching route goes through
``scan_registry`` -- no route here ever builds or receives a raw
filesystem path from a request.
"""

from __future__ import annotations

from flask import Blueprint, abort, jsonify, send_file

from web.scan_registry import ScanRegistryError, list_available_scans, resolve_scan_path, validate_scan_name

scans_bp = Blueprint("scans", __name__, url_prefix="/api")


@scans_bp.get("/health")
def health():
    return jsonify({"status": "ok"})


@scans_bp.get("/scans")
def list_scans():
    scans = list_available_scans()
    return jsonify(
        {
            "scans": [
                {"name": scan.name, "size_bytes": scan.size_bytes} for scan in scans
            ]
        }
    )


@scans_bp.get("/scans/<name>/ply")
def get_scan_ply(name: str):
    try:
        validate_scan_name(name)
    except ScanRegistryError as exc:
        abort(400, description=str(exc))

    try:
        path = resolve_scan_path(name)
    except ScanRegistryError:
        # Deliberately uniform 404 for "not found" and "resolved outside
        # the allowed directory" alike -- never distinguish a rejected
        # traversal/symlink attempt from an ordinary missing file.
        abort(404, description=f"Scan '{name}' was not found.")

    return send_file(path, mimetype="application/octet-stream", conditional=True)
