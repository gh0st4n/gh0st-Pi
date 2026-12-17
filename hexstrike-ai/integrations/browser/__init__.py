"""Browser engine integrations: Firefox, GeckoDriver and Selenium WebDriver.

The engine layer only builds and tears down a WebDriver. It knows nothing about
security analysis, findings or agents.
"""

from __future__ import annotations

from integrations.browser import firefox, geckodriver, selenium

__all__ = ["firefox", "geckodriver", "selenium"]
