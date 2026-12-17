"""Browser automation module: Firefox + GeckoDriver + Selenium WebDriver."""

from __future__ import annotations

from modules.browser_automation.exceptions import (
    BrowserActionBlocked,
    BrowserElementNotFound,
    BrowserError,
    BrowserNavigationBlocked,
    BrowserSessionError,
    BrowserTimeout,
    BrowserUnavailable,
)
from modules.browser_automation.manager import BrowserManager
from modules.browser_automation.module import BrowserAutomationModule
from modules.browser_automation.schemas import OPERATIONS, operation_metadata
from modules.browser_automation.tools import BrowserToolset

__all__ = [
    "BrowserActionBlocked",
    "BrowserAutomationModule",
    "BrowserElementNotFound",
    "BrowserError",
    "BrowserManager",
    "BrowserNavigationBlocked",
    "BrowserSessionError",
    "BrowserTimeout",
    "BrowserToolset",
    "BrowserUnavailable",
    "OPERATIONS",
    "operation_metadata",
]
