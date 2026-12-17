"""Firefox discovery and version detection."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any, Dict, Optional

from services.process_manager import ProcessManager

CANDIDATE_PATHS = (
    "/usr/bin/firefox",
    "/usr/local/bin/firefox",
    "/snap/bin/firefox",
    "/opt/firefox/firefox",
    "/usr/bin/firefox-esr",
    "/opt/firefox-esr/firefox-esr",
    "/Applications/Firefox.app/Contents/MacOS/firefox",
)
BINARY_NAMES = ("firefox", "firefox-esr", "firefox-bin")
_VERSION_RE = re.compile(r"Mozilla Firefox\s+([0-9][0-9A-Za-z.\-]*)")
_DEFAULT_PM = ProcessManager(default_timeout=20, max_output_bytes=65536)


def resolve_binary(configured: Any = "auto") -> Optional[str]:
    """Return the Firefox executable for 'auto', a path, or a name on PATH."""
    value = str(configured or "auto").strip()
    if value and value.lower() != "auto":
        candidate = Path(value).expanduser()
        if candidate.is_file():
            return str(candidate)
        found = shutil.which(value)
        return found
    for name in BINARY_NAMES:
        found = shutil.which(name)
        if found:
            return found
    for candidate in CANDIDATE_PATHS:
        if Path(candidate).is_file():
            return candidate
    return None


def version(binary: Optional[str], process_manager: Optional[ProcessManager] = None) -> Optional[str]:
    """Read `firefox --version`. Returns None when it cannot be read."""
    if not binary:
        return None
    pm = process_manager or _DEFAULT_PM
    try:
        result = pm.run([binary, "--version"])
    except Exception:  # a broken binary must not crash the platform
        return None
    text = f"{result.stdout}\n{result.stderr}"
    match = _VERSION_RE.search(text)
    return match.group(1) if match else None


def major(version_text: Optional[str]) -> Optional[int]:
    if not version_text:
        return None
    match = re.match(r"(\d+)", version_text)
    return int(match.group(1)) if match else None


def detect(configured_path: Any = "auto", *, process_manager: Optional[ProcessManager] = None) -> Dict[str, Any]:
    binary = resolve_binary(configured_path)
    found_version = version(binary, process_manager)
    return {
        "configured": str(configured_path or "auto"),
        "path": binary,
        "version": found_version,
        "major": major(found_version),
        "found": bool(binary),
        "hint": None if binary else (
            "Install Firefox (for example 'apt install firefox-esr') or set "
            "browser.firefox.binary_path in config/browser.yaml."
        ),
    }


__all__ = ["CANDIDATE_PATHS", "detect", "major", "resolve_binary", "version"]
