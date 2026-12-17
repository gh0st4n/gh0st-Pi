"""Flask application factory for the HexStrike modular platform."""

from __future__ import annotations

import argparse
from typing import Optional

from flask import Flask, jsonify

from api.middleware.errors import install_auth, install_error_handlers, install_logging
from api.routes import platform_bp
from config import get_settings
from core.bootstrap import Platform, build_platform
from services.logging import RedactionFilter

VERSION = "7.0.0"


def create_app(settings=None, platform: Optional[Platform] = None) -> Flask:
    settings = settings or get_settings()
    platform = platform or build_platform(settings)
    app = Flask(__name__)
    app.config["JSON_SORT_KEYS"] = False
    app.config["MAX_CONTENT_LENGTH"] = 1 * 1024 * 1024
    app.extensions["hexstrike"] = platform

    redactor = RedactionFilter(settings.secret_values)
    install_auth(app, settings.api_token)
    install_logging(app, platform.logger, redactor)
    install_error_handlers(app, redactor)
    app.register_blueprint(platform_bp)

    @app.get("/health")
    def health():
        tools = platform.engine.available_tools()
        return jsonify(
            {
                "status": "healthy",
                "message": "HexStrike AI modular platform is operational",
                "version": VERSION,
                "mode": "modular",
                "tools_available": sum(1 for tool in tools if tool["available"]),
                "tools_count": len(tools),
                "agents": sorted(platform.agents),
                "cache_stats": platform.engine.cache_stats(),
            }
        )

    @app.get("/")
    def index():
        return jsonify(
            {
                "name": "HexStrike AI modular platform",
                "version": VERSION,
                "docs": "docs/api.md",
                "endpoints": [
                    "/health",
                    "/api/platform/health",
                    "/api/platform/info",
                    "/api/platform/agents/<name>/run",
                    "/api/platform/runs/<run_id>",
                    "/api/platform/runs/<run_id>/report",
                ],
            }
        )

    return app


def main(argv: Optional[list] = None) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="HexStrike AI modular API server")
    parser.add_argument("--host", default=settings.host)
    parser.add_argument("--port", type=int, default=settings.port)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    app = create_app(settings)
    app.run(host=args.host, port=args.port, debug=args.debug, use_reloader=False, threaded=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
