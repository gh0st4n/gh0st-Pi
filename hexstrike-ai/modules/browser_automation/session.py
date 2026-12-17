"""One isolated Firefox session: lifecycle, navigation, tabs, cookies, storage."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.browser import BrowserConfig
from modules.browser_automation.controller import BrowserController
from modules.browser_automation.exceptions import (
    BrowserNavigationBlocked,
    BrowserSessionError,
)
from modules.browser_automation.inspector import BrowserInspector
from modules.browser_automation.network_monitor import BrowserNetworkMonitor
from modules.browser_automation.schemas import (
    ALLOWED_SCHEMES,
    cookie_record,
    page_record,
    truncate,
    validate_url,
)
from modules.browser_automation.security_analyzer import BrowserSecurityAnalyzer

MAX_HISTORY = 100
_TIMEOUT_NAMES = ("TimeoutException", "BrowserTimeout", "ScriptTimeoutException")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _is_timeout(exc: BaseException) -> bool:
    """Recognise a WebDriver timeout without importing Selenium eagerly."""
    if type(exc).__name__ in _TIMEOUT_NAMES:
        return True
    try:
        from selenium.common.exceptions import TimeoutException as SeleniumTimeout

        if isinstance(exc, SeleniumTimeout):
            return True
    except Exception:
        pass
    return "timeout" in str(exc).lower()


class BrowserSession:
    """A live WebDriver plus its isolation and evidence state."""

    def __init__(
        self,
        session_id: str,
        driver: Any,
        *,
        config: BrowserConfig,
        scope: Any = None,
        run_id: str = "",
        profile_dir: Optional[Path] = None,
        artifact_dir: Optional[Path] = None,
        metadata: Optional[Dict[str, Any]] = None,
        logger: Any = None,
    ) -> None:
        self.id = session_id
        self.driver = driver
        self.config = config
        self.scope = scope
        self.run_id = run_id
        self.profile_dir = Path(profile_dir) if profile_dir else None
        self.artifact_dir = Path(artifact_dir) if artifact_dir else None
        self.metadata: Dict[str, Any] = dict(metadata or {})
        self.created_at = _now()
        self.last_used = time.monotonic()
        self.history: List[Dict[str, Any]] = []
        self.notes: List[str] = []
        self.closed = False
        self.logger = logger
        self._lock = threading.RLock()
        self.controller = BrowserController(self)
        self.inspector = BrowserInspector(self)
        self.monitor = BrowserNetworkMonitor(self)
        self.analyzer = BrowserSecurityAnalyzer(self)
        try:
            self.monitor.install()
        except Exception as exc:  # monitoring is optional, never fatal
            self.note(f"Network monitoring not initialised: {type(exc).__name__}: {exc}")

    # -- bookkeeping ------------------------------------------------------
    def note(self, message: str) -> None:
        with self._lock:
            self.notes.append(message)
            del self.notes[:-50]

    def touch(self) -> None:
        self.last_used = time.monotonic()

    @property
    def idle_seconds(self) -> float:
        return max(0.0, time.monotonic() - self.last_used)

    def expired(self) -> bool:
        return self.idle_seconds > self.config.session.idle_timeout

    def info(self) -> Dict[str, Any]:
        return {
            "session_id": self.id,
            "created_at": self.created_at,
            "idle_seconds": round(self.idle_seconds, 1),
            "closed": self.closed,
            "url": None if self.closed else self._safe(lambda: self.driver.current_url, ""),
            "profile_isolated": self.profile_dir is not None,
            "history_entries": len(self.history),
            "headless": self.config.firefox.headless,
            "scope_enforced": bool(self.config.security.restrict_to_authorized_scope),
            "notes": list(self.notes[-10:]),
        }

    @staticmethod
    def _safe(getter: Any, default: Any = None) -> Any:
        try:
            return getter()
        except Exception:
            return default

    # -- policy -----------------------------------------------------------
    def host_allowed(self, url: str) -> bool:
        if self.scope is None or not self.config.security.restrict_to_authorized_scope:
            return True
        try:
            if hasattr(self.scope, "validate"):
                self.scope.validate(url)
                return True
            allowed, _ = self.scope.check(url)
            return bool(allowed)
        except Exception:
            return False

    def authorise(self, url: str, *, allow_blank: bool = False) -> str:
        """Validate scheme, syntax and scope before any navigation."""
        text = validate_url(url, schemes=ALLOWED_SCHEMES, allow_blank=allow_blank)
        if text == "about:blank":
            return text
        if self.config.security.restrict_to_authorized_scope and self.scope is not None:
            if hasattr(self.scope, "validate"):
                self.scope.validate(text)  # raises ScopeViolation outside policy
            else:
                allowed, reason = self.scope.check(text)
                if not allowed:
                    raise BrowserNavigationBlocked(reason, details={"url": text})
        return text

    # -- navigation -------------------------------------------------------
    def navigate(self, url: str, *, label: str = "navigate") -> Dict[str, Any]:
        target = self.authorise(url)
        started = time.monotonic()
        timed_out = False
        try:
            self.driver.get(target)
        except Exception as exc:
            name = type(exc).__name__
            if _is_timeout(exc):
                timed_out = True
                self.note(f"Page load timed out after {self.config.selenium.page_load_timeout}s: {target}")
            elif name in ("InvalidArgumentException", "InvalidSelectorException"):
                raise BrowserNavigationBlocked(
                    f"Firefox rejected the URL: {str(exc)[:200]}", details={"url": target}
                ) from exc
            elif name == "WebDriverException" and "about:blank" in str(exc):
                raise BrowserNavigationBlocked(
                    f"Firefox refused the navigation: {str(exc)[:200]}", details={"url": target}
                ) from exc
            else:
                raise BrowserSessionError(
                    f"Firefox could not open {target}: {name}: {str(exc)[:200]}",
                    details={"url": target},
                ) from exc

        final_url = self._safe(lambda: self.driver.current_url, target) or target
        if (
            self.config.security.block_unapproved_external_navigation
            and final_url != target
            and not self.host_allowed(final_url)
        ):
            self._reset_blank()
            raise BrowserNavigationBlocked(
                "Navigation left the authorized scope, so the page was unloaded",
                details={"requested": target, "final": final_url},
            )
        entry = self.record_navigation(final_url, label=label, requested=target, timed_out=timed_out)
        entry["duration"] = round(time.monotonic() - started, 3)
        return {
            "requested_url": target,
            "url": final_url,
            "title": self._safe(lambda: self.driver.title, ""),
            "timed_out": timed_out,
            "redirected": final_url != target,
            "duration": entry["duration"],
        }

    def _reset_blank(self) -> None:
        try:
            self.driver.get("about:blank")
        except Exception:
            self.note("Could not unload the blocked page")

    def enforce_post_navigation(self, final_url: str, *, requested: str) -> None:
        """Block an interaction that left the authorized scope.

        Click and submit can navigate without going through `navigate`, so the
        resulting URL gets the same scope check. A blocked page is unloaded.
        """
        if not self.config.security.block_unapproved_external_navigation:
            return
        if final_url == requested or self.host_allowed(final_url):
            return
        self._reset_blank()
        raise BrowserNavigationBlocked(
            "Navigation left the authorized scope, so the page was unloaded",
            details={"requested": requested, "final": final_url},
        )

    def record_navigation(self, url: str, *, label: str = "navigate",
                          requested: str = "", timed_out: bool = False) -> Dict[str, Any]:
        entry = {
            "url": url,
            "requested": requested or url,
            "title": self._safe(lambda: self.driver.title, ""),
            "label": label,
            "at": _now(),
            "timed_out": timed_out,
        }
        with self._lock:
            self.history.append(entry)
            del self.history[:-MAX_HISTORY]
        self.touch()
        return entry

    def history_entries(self, limit: int = 25) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self.history[-max(1, int(limit)):])

    def page_info(self) -> Dict[str, Any]:
        record = page_record(self.driver)
        record["session_id"] = self.id
        record["navigation_entries"] = len(self.history)
        return record

    # -- tabs and windows -------------------------------------------------
    def tabs(self) -> Dict[str, Any]:
        handles = self._safe(lambda: self.driver.window_handles, []) or []
        current = self._safe(lambda: self.driver.current_window_handle, "")
        return {
            "count": len(handles),
            "current": current,
            "tabs": [
                {"index": index, "handle": handle, "current": handle == current}
                for index, handle in enumerate(handles)
            ],
        }

    def new_tab(self, url: str = "") -> Dict[str, Any]:
        target = self.authorise(url) if url else ""
        try:
            self.driver.switch_to.new_window("tab")
        except Exception as exc:
            raise BrowserSessionError(
                f"Could not open a new tab: {type(exc).__name__}: {str(exc)[:200]}"
            ) from exc
        if target:
            self.navigate(target, label="new-tab")
        self.touch()
        return self.tabs()

    def switch_tab(self, handle: str = "", index: int = -1) -> Dict[str, Any]:
        handles = self._safe(lambda: self.driver.window_handles, []) or []
        if handle:
            if handle not in handles:
                raise BrowserSessionError(
                    "Unknown window handle", details={"handle": handle, "handles": handles}
                )
            target = handle
        elif index >= 0:
            if index >= len(handles):
                raise BrowserSessionError(
                    f"Tab index {index} is out of range",
                    details={"count": len(handles)},
                )
            target = handles[index]
        else:
            raise BrowserSessionError("Pass a window handle or a tab index")
        self.driver.switch_to.window(target)
        self.touch()
        return {"current": target, **self.tabs()}

    def close_tab(self, handle: str = "") -> Dict[str, Any]:
        handles = self._safe(lambda: self.driver.window_handles, []) or []
        if len(handles) <= 1:
            return {"closed": False, "reason": "one tab left; use browser_stop to end the session",
                    "tabs": self.tabs()}
        if handle:
            if handle not in handles:
                raise BrowserSessionError("Unknown window handle", details={"handle": handle})
            self.driver.switch_to.window(handle)
        closed = self._safe(lambda: self.driver.current_window_handle, "")
        try:
            self.driver.close()
        except Exception as exc:
            raise BrowserSessionError(
                f"Could not close the tab: {type(exc).__name__}: {str(exc)[:200]}"
            ) from exc
        remaining = self._safe(lambda: self.driver.window_handles, []) or []
        if remaining:
            self.driver.switch_to.window(remaining[0])
        self.touch()
        return {"closed": True, "closed_handle": closed, "tabs": self.tabs()}

    # -- cookies and storage ----------------------------------------------
    def cookies(self, include_values: bool = False) -> Dict[str, Any]:
        raw = self._safe(lambda: self.driver.get_cookies(), []) or []
        records = [cookie_record(cookie, include_value=include_values) for cookie in raw]
        return {
            "count": len(records),
            "values_redacted": not include_values,
            "cookies": records,
        }

    def storage(self, kind: str = "both", limit: int = 25) -> Dict[str, Any]:
        script = (
            "const read = (store, name) => {"
            "  const out = [];"
            "  for (let i = 0; i < store.length && i < 200; i += 1) {"
            "    const key = store.key(i);"
            "    const value = store.getItem(key) || '';"
            "    out.push({key: key, value_length: value.length,"
            "              value_preview: value.slice(0, 80)});"
            "  }"
            "  return {name: name, count: store.length, entries: out};"
            "};"
            "const result = {};"
            "if (arguments[0] !== 'session') { result.local = read(window.localStorage, 'local'); }"
            "if (arguments[0] !== 'local') { result.session = read(window.sessionStorage, 'session'); }"
            "return result;"
        )
        collected = self.driver.execute_script(script, kind) or {}
        limit = max(1, min(int(limit), 200))
        for section in collected.values():
            if isinstance(section, dict) and isinstance(section.get("entries"), list):
                section["entries"] = section["entries"][:limit]
                section["returned"] = len(section["entries"])
        self.touch()
        return {"kind": kind, "storage": collected}

    # -- lifecycle --------------------------------------------------------
    def health(self) -> Dict[str, Any]:
        if self.closed:
            return {"ok": False, "detail": "session is closed"}
        try:
            self.driver.current_url
            self.driver.window_handles
            return {"ok": True, "detail": "responsive"}
        except Exception as exc:
            return {"ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:200]}"}

    def close(self) -> Dict[str, Any]:
        if self.closed:
            return {"closed": True, "already_closed": True}
        self.monitor.shutdown()
        driver_error = None
        try:
            self.driver.quit()
        except Exception as exc:
            driver_error = f"{type(exc).__name__}: {str(exc)[:200]}"
        profile = {"removed": False}
        if self.profile_dir is not None:
            try:
                from integrations.browser.selenium import clean_profile_dir

                profile = clean_profile_dir(self.profile_dir)
            except Exception as exc:
                profile = {"removed": False, "error": str(exc)[:200]}
        self.closed = True
        return {
            "closed": True,
            "already_closed": False,
            "driver_error": driver_error,
            "profile": profile,
        }


__all__ = ["BrowserSession"]
