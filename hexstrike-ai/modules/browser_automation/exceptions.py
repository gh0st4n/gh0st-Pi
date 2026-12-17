"""Browser automation errors with actionable diagnostics.

`BrowserError` and `BrowserUnavailable` live in `core.exceptions` because the
browser backend in `integrations/browser/` raises them as well, and lower layers
must not import `modules/`.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from core.exceptions import (  # noqa: F401  (re-exported for the module layer)
    BrowserError,
    BrowserUnavailable,
    ValidationError,
)


class BrowserSessionError(BrowserError):
    """Unknown, expired or over the limit browser session."""


class BrowserNavigationBlocked(ValidationError):
    """Navigation refused by policy: scheme, scope or redirect."""

    def __init__(self, message: str, *, details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message, details=details or {})


class BrowserActionBlocked(BrowserError):
    """Action refused: restricted script, or an unapproved sensitive step."""


class BrowserTimeout(BrowserError):
    """A browser wait or navigation exceeded its time limit."""


class BrowserElementNotFound(BrowserError):
    """Selector matched no element."""


__all__ = [
    "BrowserActionBlocked",
    "BrowserElementNotFound",
    "BrowserError",
    "BrowserNavigationBlocked",
    "BrowserSessionError",
    "BrowserTimeout",
    "BrowserUnavailable",
]
