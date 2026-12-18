"""Flask application factory for the Virgin 5 backend API.

Virgin 5, Stage 5A.

CORS: the Vite dev server normally proxies ``/api/*`` to this backend
(see ``website/vite.config.js``), so the browser never sees a
cross-origin request in the intended development workflow. The small
allowlist below is defense in depth only, for the case where the
frontend is reached directly on its own dev-server origin instead of
through the proxy (or during manual ``curl``/API testing from a
browser console) -- it is deliberately NOT a wildcard, and it only ever
echoes back an Origin that is already in the allowlist, never an
arbitrary request-supplied value.
"""

from __future__ import annotations

from flask import Flask, Response, jsonify
from werkzeug.exceptions import HTTPException

# Default Vite dev-server origins (see website/vite.config.js's `server.port`).
# Additional origins can be supplied via create_app(extra_allowed_origins=...)
# for e.g. a non-default dev port -- never via a request header or query
# parameter.
_DEFAULT_ALLOWED_ORIGINS = frozenset(
    {
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    }
)


def create_app(extra_allowed_origins=None) -> Flask:
    app = Flask(__name__)
    # No DEBUG mode by default -- Werkzeug's debugger allows arbitrary
    # code execution if ever reachable, so it must stay off unless a
    # caller explicitly opts in (see server.py's --debug flag), and even
    # then the server only binds to 127.0.0.1 (server.py).
    app.config["DEBUG"] = False

    allowed_origins = set(_DEFAULT_ALLOWED_ORIGINS)
    if extra_allowed_origins:
        allowed_origins.update(extra_allowed_origins)
    app.config["ALLOWED_ORIGINS"] = allowed_origins

    from web.dimension_routes import dimensions_bp
    from web.measurement_routes import measurements_bp
    from web.scan_routes import scans_bp

    app.register_blueprint(scans_bp)
    app.register_blueprint(measurements_bp)
    app.register_blueprint(dimensions_bp)

    @app.errorhandler(HTTPException)
    def _json_error(error: HTTPException):
        # This is a JSON-only API; Flask/Werkzeug's default HTML error
        # page would otherwise be the body of every 400/404/500 response,
        # which the frontend (api.js) would then have to scrape instead
        # of simply reading `description`.
        response = jsonify({"error": error.name, "description": error.description})
        response.status_code = error.code or 500
        return response

    @app.after_request
    def _apply_cors_allowlist(response: Response) -> Response:
        from flask import request

        origin = request.headers.get("Origin")
        if origin and origin in app.config["ALLOWED_ORIGINS"]:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        return response

    return app
