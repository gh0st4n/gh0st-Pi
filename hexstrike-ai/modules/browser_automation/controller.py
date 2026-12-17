"""Browser interaction: selectors, clicks, forms, scrolling, scripts, evidence."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.exceptions import ValidationError
from modules.browser_automation.exceptions import (
    BrowserActionBlocked,
    BrowserElementNotFound,
    BrowserUnavailable,
)
from modules.browser_automation.schemas import (
    element_record,
    redact_value,
    strategy_for,
    truncate,
    validate_script,
    validate_selector,
    wrap_script,
)

MAX_SCRIPT_RESULT = 4000


def _json_safe(value: Any, depth: int = 0) -> Any:
    """Convert a script result into something JSON serialisable."""
    if depth > 4:
        return truncate(repr(value), 200)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return truncate(value, 500)
    if isinstance(value, (list, tuple)):
        return [_json_safe(item, depth + 1) for item in list(value)[:50]]
    if isinstance(value, dict):
        return {str(key): _json_safe(item, depth + 1) for key, item in list(value.items())[:50]}
    return truncate(repr(value), 200)


class BrowserController:
    """Element selection and interaction for one session."""

    def __init__(self, session: Any) -> None:
        self.session = session

    @property
    def driver(self) -> Any:
        return self.session.driver

    # -- internal helpers -------------------------------------------------
    def _elements(self, selector: str, by: str) -> List[Any]:
        try:
            return self.driver.find_elements(strategy_for(by), selector) or []
        except Exception as exc:  # malformed XPath and similar
            raise ValidationError(
                f"Selector could not be evaluated: {selector}",
                details={"by": by, "error": f"{type(exc).__name__}: {str(exc)[:200]}"},
            ) from exc

    def _first(self, selector: str, by: str) -> Any:
        elements = self._elements(selector, by)
        if not elements:
            raise BrowserElementNotFound(
                f"No element matched the selector: {selector}",
                details={"selector": selector, "by": by},
            )
        return elements[0]

    def wait_for(self, selector: str, by: str = "css", timeout: int = 10,
                 state: str = "present") -> Optional[Any]:
        """Wait for an element. Returns None when the wait expires."""
        selector, by = validate_selector(selector, by)
        if state not in ("present", "visible", "clickable"):
            raise ValidationError("state must be present, visible or clickable")
        try:
            from selenium.common.exceptions import TimeoutException as SeleniumTimeout
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.support.ui import WebDriverWait
        except ImportError as exc:  # pragma: no cover - dependency guard
            raise BrowserUnavailable("Selenium is required for waits and clicks") from exc
        condition = {
            "present": EC.presence_of_element_located,
            "visible": EC.visibility_of_element_located,
            "clickable": EC.element_to_be_clickable,
        }[state]
        try:
            return WebDriverWait(self.driver, max(0, int(timeout))).until(
                condition((strategy_for(by), selector))
            )
        except SeleniumTimeout:
            return None
        except Exception:
            return None

    # -- inspection -------------------------------------------------------
    def find(self, selector: str, by: str = "css", limit: int = 25) -> Dict[str, Any]:
        selector, by = validate_selector(selector, by)
        elements = self._elements(selector, by)
        records = [element_record(element) for element in elements[: max(1, int(limit))]]
        return {
            "selector": selector,
            "by": by,
            "count": len(elements),
            "returned": len(records),
            "elements": records,
        }

    def dom(self, selector: str = "", by: str = "css", max_chars: int = 20000) -> Dict[str, Any]:
        if selector:
            selector, by = validate_selector(selector, by)
            element = self._first(selector, by)
            html = element.get_attribute("outerHTML") or ""
            source = "element"
        else:
            html = self.driver.page_source or ""
            source = "document"
        limit = max(200, min(int(max_chars), 200_000))
        return {
            "source": source,
            "url": self.driver.current_url,
            "length": len(html),
            "truncated": len(html) > limit,
            "html": html[:limit],
        }

    # -- interaction ------------------------------------------------------
    def click(self, selector: str, by: str = "css", wait: int = 10) -> Dict[str, Any]:
        selector, by = validate_selector(selector, by)
        before = self.driver.current_url
        element = self.wait_for(selector, by, wait, "clickable") or self._first(selector, by)
        record = element_record(element)
        try:
            element.click()
        except Exception as exc:
            raise BrowserActionBlocked(
                f"Click failed on {selector}: {type(exc).__name__}: {str(exc)[:200]}"
            ) from exc
        self.session.touch()
        after = self.driver.current_url
        if after != before:
            self.session.enforce_post_navigation(after, requested=before)
            self.session.record_navigation(after, label=f"click:{selector}", requested=before)
        return {
            "selector": selector,
            "by": by,
            "clicked": record,
            "url_before": before,
            "url_after": after,
            "navigated": after != before,
        }

    def fill(self, selector: str, by: str = "css", value: str = "", clear: bool = True,
             sensitive: bool = False) -> Dict[str, Any]:
        selector, by = validate_selector(selector, by)
        text = "" if value is None else str(value)
        if "\x00" in text:
            raise ValidationError("value contains a null byte")
        element = self.wait_for(selector, by, 10, "visible") or self._first(selector, by)
        record = element_record(element)
        if record["disabled"]:
            raise BrowserActionBlocked(f"Element is disabled: {selector}")
        try:
            if clear:
                element.clear()
            element.send_keys(text)
            method = "send_keys"
        except Exception:
            script = (
                "const el = arguments[0]; el.value = arguments[1];"
                "el.dispatchEvent(new Event('input', {bubbles: true}));"
                "el.dispatchEvent(new Event('change', {bubbles: true})); return true;"
            )
            self.driver.execute_script(script, element, text)
            method = "script"
        self.session.touch()
        return {
            "selector": selector,
            "by": by,
            "filled": True,
            "method": method,
            "field": record["tag"],
            "field_type": record["type"],
            "value_length": len(text),
            "value": "<sensitive, not echoed>" if sensitive else redact_value(text),
        }

    def submit(self, selector: str, by: str = "css") -> Dict[str, Any]:
        selector, by = validate_selector(selector, by)
        before = self.driver.current_url
        element = self._first(selector, by)
        record = element_record(element)
        submitted = "none"
        try:
            if record["tag"] == "form":
                element.submit()
                submitted = "form"
            else:
                forms = element.find_elements("xpath", "./ancestor::form[1]")
                if forms:
                    forms[0].submit()
                    submitted = "ancestor-form"
                else:
                    element.send_keys("\n")
                    submitted = "enter-key"
        except Exception as exc:
            raise BrowserActionBlocked(
                f"Submit failed on {selector}: {type(exc).__name__}: {str(exc)[:200]}"
            ) from exc
        self.session.touch()
        after = self.driver.current_url
        if after != before:
            self.session.enforce_post_navigation(after, requested=before)
            self.session.record_navigation(after, label=f"submit:{selector}", requested=before)
        return {
            "selector": selector,
            "by": by,
            "submitted": submitted,
            "form": record,
            "url_before": before,
            "url_after": after,
            "navigated": after != before,
        }

    def scroll(self, x: int = 0, y: int = 0, selector: str = "", by: str = "css") -> Dict[str, Any]:
        if selector:
            selector, by = validate_selector(selector, by)
            element = self._first(selector, by)
            self.driver.execute_script(
                "arguments[0].scrollIntoView({block: 'center', inline: 'center'}); return true;",
                element,
            )
            mode = "element"
        else:
            self.driver.execute_script(
                "window.scrollBy(arguments[0] || 0, arguments[1] || 0); return true;",
                max(0, int(x)), max(0, int(y)),
            )
            mode = "by-offset"
        self.session.touch()
        position = self.driver.execute_script(
            "return {x: window.scrollX, y: window.scrollY};"
        ) or {}
        return {"mode": mode, "requested": {"x": int(x), "y": int(y)},
                "position": position, "selector": selector or None}

    def execute_script(self, script: str) -> Dict[str, Any]:
        max_length = self.session.config.security.max_script_length
        script = validate_script(script, max_length)
        try:
            raw = self.driver.execute_script(wrap_script(script))
        except Exception as exc:
            raise BrowserActionBlocked(
                f"Script failed: {type(exc).__name__}: {str(exc)[:300]}"
            ) from exc
        self.session.touch()
        safe = _json_safe(raw)
        encoded = json.dumps(safe, default=str)
        return {
            "executed": True,
            "result": safe if len(encoded) <= MAX_SCRIPT_RESULT else truncate(encoded, MAX_SCRIPT_RESULT),
            "result_truncated": len(encoded) > MAX_SCRIPT_RESULT,
            "limits": {"max_script_length": max_length, "script_timeout": str(
                self.session.config.selenium.script_timeout) + "s"},
        }

    # -- evidence ---------------------------------------------------------
    def screenshot(self, full_page: bool = False) -> Dict[str, Any]:
        directory = self.session.artifact_dir
        if directory is None:
            raise BrowserActionBlocked("No artifact directory is configured for this session")
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        prefix = f"{self.session.run_id or 'run'}-{self.session.id}-{stamp}"
        path = directory / f"{prefix}-screenshot.png"
        method = "viewport"
        if full_page:
            try:
                if self.driver.save_full_page_screenshot(str(path)):
                    method = "full-page"
                else:
                    path = directory / f"{prefix}-viewport.png"
                    self.driver.save_screenshot(str(path))
            except Exception:
                path = directory / f"{prefix}-viewport.png"
                self.driver.save_screenshot(str(path))
        else:
            if not self.driver.save_screenshot(str(path)):
                raise BrowserActionBlocked("Firefox did not write the screenshot file")
        self.session.touch()
        size = path.stat().st_size if path.exists() else 0
        return {
            "path": str(path),
            "bytes": size,
            "method": method,
            "full_page_requested": bool(full_page),
            "url": self.driver.current_url,
            "title": self.driver.title,
            "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    def back(self) -> Dict[str, Any]:
        self.driver.back()
        time.sleep(0.05)
        self.session.touch()
        return {"url": self.driver.current_url, "title": self.driver.title, "direction": "back"}

    def forward(self) -> Dict[str, Any]:
        self.driver.forward()
        time.sleep(0.05)
        self.session.touch()
        return {"url": self.driver.current_url, "title": self.driver.title, "direction": "forward"}


__all__ = ["BrowserController"]
