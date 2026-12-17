"""Exception hierarchy shared by every HexStrike module."""

from __future__ import annotations

from typing import Any, Dict, Optional


class HexStrikeError(Exception):
    """Base class for all platform errors."""

    def __init__(self, message: str, *, details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_dict(self) -> Dict[str, Any]:
        return {"error": self.message, "type": type(self).__name__, "details": self.details}


class ConfigurationError(HexStrikeError):
    """Invalid or missing configuration."""


class ValidationError(HexStrikeError):
    """Input did not pass validation."""


class ScopeViolation(ValidationError):
    """Target is outside the authorized scope."""


class ApprovalRequired(HexStrikeError):
    """The action needs a valid approval token."""


class RegistryError(HexStrikeError):
    """Base class for registry failures."""


class RegistrationError(RegistryError):
    """Duplicate or invalid registration."""


class LookupError_(RegistryError):
    """Requested registry entry does not exist."""


class ToolNotFound(LookupError_):
    """Unknown tool name."""


class ToolUnavailable(HexStrikeError):
    """Tool is known but the binary or library is not installed."""


class ToolNotPermitted(HexStrikeError):
    """Tool is outside the whitelist of the current agent."""


class ToolExecutionError(HexStrikeError):
    """Tool process failed to start or finish."""


class ToolTimeout(ToolExecutionError):
    """Tool process exceeded its time limit."""


class ParseError(HexStrikeError):
    """Tool output could not be parsed."""


class ModuleNotFound_(LookupError_):
    """Unknown domain module name."""


class AgentNotFound(LookupError_):
    """Unknown agent name."""


class LifecycleError(HexStrikeError):
    """Lifecycle hook failed."""


class RouterError(HexStrikeError):
    """The shared gh0st-Pi Task Router could not serve the request."""


class BrowserError(HexStrikeError):
    """Browser automation failure."""


class BrowserUnavailable(BrowserError):
    """Firefox, GeckoDriver or Selenium is missing or unusable."""
