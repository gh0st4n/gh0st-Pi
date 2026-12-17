"""Structured logging with secret redaction."""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Tuple

_RESERVED = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__)


class JsonFormatter(logging.Formatter):
    """One JSON object per line with any extra structured fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


class RedactionFilter(logging.Filter):
    """Replace known secret values and common credential patterns."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self.secrets: Tuple[str, ...] = tuple(sorted({s for s in secrets if s}, key=len, reverse=True))

    def redact(self, text: str) -> str:
        import re

        cleaned = text
        for secret in self.secrets:
            cleaned = cleaned.replace(secret, "***")
        cleaned = re.sub(r"(?i)(authorization:\s*bearer\s+)\S+", r"\1***", cleaned)
        cleaned = re.sub(r"(?i)((?:api[_-]?key|token|password)\s*[=:]\s*)\S+", r"\1***", cleaned)
        return cleaned

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self.redact(record.msg)
        if record.args:
            record.args = tuple(
                self.redact(a) if isinstance(a, str) else a for a in (record.args if isinstance(record.args, tuple) else (record.args,))
            )
        return True


def setup_logging(
    level: str = "INFO",
    *,
    json_output: bool = True,
    log_file: str | os.PathLike | None = None,
    secrets: Iterable[str] = (),
    logger_name: str = "hexstrike",
) -> logging.Logger:
    """Configure the platform logger once and return it."""
    logger = logging.getLogger(logger_name)
    logger.setLevel(getattr(logging, str(level).upper(), logging.INFO))
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    redaction = RedactionFilter(secrets)
    formatter: logging.Formatter = (
        JsonFormatter()
        if json_output
        else logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )

    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(formatter)
    stream.addFilter(redaction)
    logger.addHandler(stream)

    if log_file:
        from pathlib import Path

        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        file_handler.addFilter(redaction)
        logger.addHandler(file_handler)

    return logger


def get_logger(name: str = "hexstrike") -> logging.Logger:
    return logging.getLogger(name)


def log_event(logger: logging.Logger, level: int, event: str, **fields: Any) -> None:
    """Emit a structured event without string formatting of secrets."""
    logger.log(level, event, extra={"event": event, **fields})
