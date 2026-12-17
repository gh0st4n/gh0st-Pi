"""API middleware: authentication, request logging and error mapping."""

from __future__ import annotations

import hmac
import logging
import time
import uuid
from typing import Any

from flask import Flask, Request, Response, g, jsonify, request

from core.exceptions import (
    ApprovalRequired,
    ConfigurationError,
    HexStrikeError,
    LookupError_,
    ScopeViolation,
    ToolUnavailable,
    ValidationError,
)
from services.logging import RedactionFilter


def token_from_request(http_request: Request) -> str:
    header = http_request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return http_request.headers.get("X-API-Token", "").strip()


def install_auth(app: Flask, api_token: str | None) -> None:
    """Require a bearer token when HEXSTRIKE_API_TOKEN is set."""

    @app.before_request
    def _enforce_token() -> Any:
        if not api_token:
            return None
        if request.path.rstrip("/") in ("", "/health"):
            return None
        provided = token_from_request(request)
        if not provided or not hmac.compare_digest(provided.encode(), api_token.encode()):
            return jsonify({"error": "Unauthorized", "type": "AuthError"}), 401
        return None


def install_logging(app: Flask, logger: logging.Logger, redactor: RedactionFilter) -> None:
    @app.before_request
    def _start_timer() -> None:
        g.request_id = uuid.uuid4().hex[:12]
        g.started = time.monotonic()

    @app.after_request
    def _log_request(response: Response) -> Response:
        duration = time.monotonic() - getattr(g, "started", time.monotonic())
        logger.info(
            "http_request",
            extra={
                "event": "http_request",
                "request_id": getattr(g, "request_id", ""),
                "method": request.method,
                "path": redactor.redact(request.path),
                "status": response.status_code,
                "duration": round(duration, 4),
            },
        )
        response.headers["X-Request-Id"] = getattr(g, "request_id", "")
        return response


STATUS_MAP: tuple[tuple[type, int], ...] = (
    (ScopeViolation, 403),
    (ApprovalRequired, 403),
    (ValidationError, 400),
    (ToolUnavailable, 503),
    (LookupError_, 404),
    (ConfigurationError, 500),
    (HexStrikeError, 500),
)


def install_error_handlers(app: Flask, redactor: RedactionFilter) -> None:
    @app.errorhandler(Exception)
    def _handle(error: Exception) -> Any:
        from werkzeug.exceptions import HTTPException

        if isinstance(error, HTTPException):
            return (
                jsonify({"error": error.description, "type": error.name}),
                error.code or 500,
            )
        status = 500
        for exc_type, code in STATUS_MAP:
            if isinstance(error, exc_type):
                status = code
                break
        payload = (
            error.to_dict()
            if isinstance(error, HexStrikeError)
            else {"error": f"{type(error).__name__}: {error}", "type": type(error).__name__}
        )
        payload["error"] = redactor.redact(str(payload.get("error", "")))
        if isinstance(error, HexStrikeError):
            payload["details"] = {
                key: redactor.redact(str(value)) if isinstance(value, str) else value
                for key, value in (error.details or {}).items()
            }
        return jsonify(payload), status
