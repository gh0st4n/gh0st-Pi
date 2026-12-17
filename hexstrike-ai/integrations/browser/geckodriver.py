"""GeckoDriver discovery, version detection and compatibility policy."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any, Dict, Optional

from services.process_manager import ProcessManager

CANDIDATE_PATHS = (
    "/usr/local/bin/geckodriver",
    "/usr/bin/geckodriver",
    "/snap/bin/geckodriver",
    "/opt/geckodriver/geckodriver",
)
_VERSION_RE = re.compile(r"geckodriver\s+([0-9][0-9A-Za-z.\-]*)")
_DEFAULT_PM = ProcessManager(default_timeout=20, max_output_bytes=65536)

# Selenium 4.15 is the first release with stable Firefox WebDriver BiDi support.
MIN_SELENIUM = (4, 15)
# Firefox 100 and newer need GeckoDriver 0.31 or newer.
MIN_GECKODRIVER_FOR_NEW_FIREFOX = (0, 31)
MIN_GECKODRIVER_FOR_OLD_FIREFOX = (0, 30)
NEW_FIREFOX_MAJOR = 100


def resolve_path(configured: Any = "auto") -> Optional[str]:
    """Return the GeckoDriver executable for 'auto', a path, or a name on PATH."""
    value = str(configured or "auto").strip()
    if value and value.lower() != "auto":
        candidate = Path(value).expanduser()
        if candidate.is_file():
            return str(candidate)
        return shutil.which(value)
    found = shutil.which("geckodriver")
    if found:
        return found
    for candidate in CANDIDATE_PATHS:
        if Path(candidate).is_file():
            return candidate
    return None


def version(path: Optional[str], process_manager: Optional[ProcessManager] = None) -> Optional[str]:
    """Read `geckodriver --version`. Returns None when it cannot be read."""
    if not path:
        return None
    pm = process_manager or _DEFAULT_PM
    try:
        result = pm.run([path, "--version"])
    except Exception:
        return None
    text = f"{result.stdout}\n{result.stderr}"
    match = _VERSION_RE.search(text)
    return match.group(1) if match else None


def parsed(version_text: Optional[str]) -> Optional[tuple]:
    if not version_text:
        return None
    parts = re.findall(r"\d+", version_text)
    if not parts:
        return None
    return tuple(int(part) for part in parts[:3])


def detect(configured_path: Any = "auto", *, process_manager: Optional[ProcessManager] = None) -> Dict[str, Any]:
    path = resolve_path(configured_path)
    found_version = version(path, process_manager)
    return {
        "configured": str(configured_path or "auto"),
        "path": path,
        "version": found_version,
        "parsed": parsed(found_version),
        "found": bool(path),
        "hint": None if path else (
            "GeckoDriver is not installed and automatic download is off. Install "
            "geckodriver 0.31+ for your Firefox version, set browser.geckodriver.path "
            "in config/browser.yaml, or set auto_download: true to accept the download."
        ),
    }


def compatibility(firefox_info: Dict[str, Any], geckodriver_info: Dict[str, Any],
                  selenium_version: Optional[str]) -> Dict[str, Any]:
    """Check that Firefox, GeckoDriver and Selenium can work together.

    The result is advisory: `status` is `ok`, `warn`, `unsupported` or `unknown`.
    """
    issues = []
    warnings = []
    selenium_parsed = parsed(selenium_version)
    if selenium_parsed is None:
        issues.append("Selenium WebDriver is not importable")
    elif selenium_parsed[:2] < MIN_SELENIUM:
        warnings.append(
            f"Selenium {selenium_version} is older than 4.15; Firefox WebDriver BiDi "
            "monitoring is not available"
        )

    firefox_major = firefox_info.get("major")
    gecko_parsed = geckodriver_info.get("parsed")
    if not firefox_info.get("found"):
        issues.append("Firefox executable was not found")
    if not geckodriver_info.get("found"):
        warnings.append("GeckoDriver executable was not found")

    if firefox_major is not None and gecko_parsed is not None:
        minimum = (
            MIN_GECKODRIVER_FOR_NEW_FIREFOX
            if firefox_major >= NEW_FIREFOX_MAJOR
            else MIN_GECKODRIVER_FOR_OLD_FIREFOX
        )
        if gecko_parsed[:2] < minimum:
            issues.append(
                f"GeckoDriver {geckodriver_info.get('version')} is too old for Firefox "
                f"{firefox_info.get('version')}; use {'.'.join(str(p) for p in minimum)}+"
            )

    if issues:
        status = "unsupported"
    elif warnings:
        status = "warn"
    elif firefox_major is None or gecko_parsed is None or selenium_parsed is None:
        status = "unknown"
    else:
        status = "ok"
    return {
        "status": status,
        "issues": issues,
        "warnings": warnings,
        "firefox": firefox_info.get("version"),
        "geckodriver": geckodriver_info.get("version"),
        "selenium": selenium_version,
    }


__all__ = ["CANDIDATE_PATHS", "compatibility", "detect", "parsed", "resolve_path", "version"]
