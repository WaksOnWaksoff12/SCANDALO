"""Virgin 5 backend server entry point.

Usage:
    python backend/server.py [--port PORT] [--debug]

Binds to 127.0.0.1 ONLY -- there is deliberately no --host flag. The
scan data this API serves is private research data (CLAUDE.md section 8;
also see scans/.gitignore), so this server is not meant to be reachable
from any other machine at this project stage. If a future milestone
needs remote access, that is a distinct decision requiring its own
explicit approval and threat-model review, not a flag to flip here.

--debug enables Flask's debug reloader for local development
convenience only; Werkzeug's interactive debugger (which allows
arbitrary code execution from the browser) is still a meaningful risk
even on localhost on a shared machine, so it defaults to off.
"""

from __future__ import annotations

import argparse

from web.app import create_app

HOST = "127.0.0.1"
DEFAULT_PORT = 5000


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="server.py",
        description="Run the Virgin 5 backend API, bound to 127.0.0.1 only.",
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--debug", action="store_true")
    return parser


def main(argv=None) -> None:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    app = create_app()
    print(f"SCANDALO backend API listening on http://{HOST}:{args.port} (localhost only)")
    app.run(host=HOST, port=args.port, debug=args.debug)


if __name__ == "__main__":
    main()
