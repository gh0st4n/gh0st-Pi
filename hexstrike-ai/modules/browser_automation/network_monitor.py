"""Network and resource observation for one browser session.

Firefox support varies by version, so every capability is detected at runtime:

* WebDriver BiDi gives request methods, response status codes and redirects.
* The performance timeline gives resource URLs, types, timing and transfer size
  on every Firefox version, but no HTTP method and no status code.

The monitor reports what it really has and marks the rest as unavailable. It
never invents a method or a status code.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

PERFORMANCE_SCRIPT = """
const resources = performance.getEntriesByType('resource').map(function (entry) {
  return {
    url: entry.name,
    initiator: entry.initiatorType || null,
    duration_ms: Math.round(entry.duration),
    transfer_size: entry.transferSize,
    start_time_ms: Math.round(entry.startTime),
    protocol: entry.nextHopProtocol || null
  };
});
const navigation = performance.getEntriesByType('navigation').map(function (entry) {
  return {url: entry.name, redirect_count: entry.redirectCount,
          duration_ms: Math.round(entry.duration), type: entry.type || null};
});
return {resources: resources, navigation: navigation};
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _payload(data: Any) -> Dict[str, Any]:
    if isinstance(data, dict):
        candidate = data.get("params") if isinstance(data.get("params"), dict) else data
        return candidate
    params = getattr(data, "params", None)
    return params if isinstance(params, dict) else {}


class BrowserNetworkMonitor:
    """Collects request metadata from the sources this session really supports."""

    def __init__(self, session: Any) -> None:
        self.session = session
        self.max_events = int(session.config.network.max_events)
        self.enabled = bool(session.config.network.monitoring)
        self.bidi_available = False
        self.bidi_reason = "not attempted"
        self.console_available = False
        self.console_reason = "not attempted"
        self.console_messages: List[Dict[str, Any]] = []
        self._events: List[Dict[str, Any]] = []
        self._lock = threading.RLock()
        self._handlers: List[Any] = []

    # -- setup ------------------------------------------------------------
    def install(self) -> Dict[str, Any]:
        if not self.enabled:
            self.bidi_reason = "monitoring is disabled in config/browser.yaml"
            self.console_reason = self.bidi_reason
            return self.capabilities()
        mode = self.session.config.network.use_webdriver_bidi
        if mode == "off":
            self.bidi_reason = "network.use_webdriver_bidi is 'off'"
        else:
            self._install_bidi()
        self._install_console()
        return self.capabilities()

    def _install_bidi(self) -> None:
        driver = self.session.driver
        try:
            network = driver.network
        except Exception as exc:
            self.bidi_available = False
            self.bidi_reason = (
                "WebDriver BiDi is not active in this session "
                f"({type(exc).__name__}: {str(exc)[:160]})"
            )
            return
        try:
            network.add_request_handler(callback=self._on_request)
            network.add_response_handler(callback=self._on_response)
            self.bidi_available = True
            self.bidi_reason = "active"
        except Exception as exc:
            self.bidi_available = False
            self.bidi_reason = (
                f"BiDi network handlers unavailable ({type(exc).__name__}: {str(exc)[:160]})"
            )

    def _install_console(self) -> None:
        try:
            script = self.session.driver.script
            script.add_console_message_handler(self._on_console)
            self.console_available = True
            self.console_reason = "active"
        except Exception as exc:
            self.console_available = False
            self.console_reason = (
                f"console log capture unavailable ({type(exc).__name__}: {str(exc)[:160]})"
            )

    # -- callbacks --------------------------------------------------------
    def _on_request(self, *args: Any, **kwargs: Any) -> None:
        data = _payload(args[0] if args else kwargs)
        request = data.get("request") if isinstance(data.get("request"), dict) else {}
        url = request.get("url") or data.get("url")
        if not url:
            return
        self._record({
            "kind": "request",
            "source": "bidi",
            "url": str(url)[:2000],
            "method": request.get("method") or data.get("method"),
            "status": None,
            "navigation": data.get("navigation") or data.get("is_navigation"),
            "received_at": _now(),
        })

    def _on_response(self, *args: Any, **kwargs: Any) -> None:
        data = _payload(args[0] if args else kwargs)
        response = data.get("response") if isinstance(data.get("response"), dict) else {}
        url = response.get("url") or data.get("url")
        if not url:
            return
        self._record({
            "kind": "response",
            "source": "bidi",
            "url": str(url)[:2000],
            "method": None,
            "status": response.get("status") or data.get("status"),
            "mime_type": (response.get("mimeType") or data.get("mimeType")),
            "received_at": _now(),
        })

    def _on_console(self, *args: Any, **kwargs: Any) -> None:
        data = _payload(args[0] if args else kwargs)
        text = str(data.get("text") or data.get("args") or "")[:500]
        with self._lock:
            self.console_messages.append(
                {"level": data.get("level") or data.get("type"), "text": text}
            )
            del self.console_messages[:-100]

    def _record(self, event: Dict[str, Any]) -> None:
        with self._lock:
            self._events.append(event)
            del self._events[:-self.max_events]

    # -- collection -------------------------------------------------------
    def collect_resources(self) -> List[Dict[str, Any]]:
        """Read the performance timeline. Works without BiDi."""
        if not self.enabled:
            return []
        try:
            data = self.session.driver.execute_script(PERFORMANCE_SCRIPT) or {}
        except Exception:
            return []
        events: List[Dict[str, Any]] = []
        for resource in data.get("resources", [])[: self.max_events]:
            url = resource.get("url")
            if not url:
                continue
            events.append({
                "kind": "resource",
                "source": "performance",
                "url": str(url)[:2000],
                "method": None,
                "status": None,
                "initiator": resource.get("initiator"),
                "duration_ms": resource.get("duration_ms"),
                "transfer_size": resource.get("transfer_size"),
                "protocol": resource.get("protocol"),
            })
        for navigation in data.get("navigation", [])[:10]:
            events.append({
                "kind": "navigation",
                "source": "performance",
                "url": str(navigation.get("url") or "")[:2000],
                "method": None,
                "status": None,
                "redirect_count": navigation.get("redirect_count"),
                "duration_ms": navigation.get("duration_ms"),
            })
        return events

    def events(self, *, limit: int = 50, source: str = "all") -> List[Dict[str, Any]]:
        collected: List[Dict[str, Any]] = []
        if source in ("all", "bidi"):
            with self._lock:
                collected.extend(self._events)
        if source in ("all", "performance"):
            collected.extend(self.collect_resources())
        seen = set()
        unique: List[Dict[str, Any]] = []
        for event in collected:
            key = (event.get("kind"), event.get("source"), event.get("url"), event.get("status"))
            if key in seen:
                continue
            seen.add(key)
            unique.append(event)
        return unique[-max(1, int(limit)):]

    def summary(self) -> Dict[str, Any]:
        events = self.events(limit=self.max_events)
        domains: Dict[str, int] = {}
        statuses: Dict[str, int] = {}
        kinds: Dict[str, int] = {}
        for event in events:
            url = event.get("url") or ""
            host = ""
            if "://" in url:
                host = url.split("://", 1)[1].split("/", 1)[0]
            if host:
                domains[host] = domains.get(host, 0) + 1
            status = event.get("status")
            if status is not None:
                statuses[str(status)] = statuses.get(str(status), 0) + 1
            kinds[str(event.get("kind"))] = kinds.get(str(event.get("kind")), 0) + 1
        return {
            "events_total": len(events),
            "counts_by_kind": kinds,
            "domains": dict(sorted(domains.items(), key=lambda item: item[1], reverse=True)[:20]),
            "status_codes": statuses,
            "capabilities": self.capabilities(),
        }

    def capabilities(self) -> Dict[str, Any]:
        return {
            "monitoring_enabled": self.enabled,
            "webdriver_bidi": {
                "configured": self.session.config.network.use_webdriver_bidi,
                "available": self.bidi_available,
                "reason": self.bidi_reason,
            },
            "performance_timings": {
                "available": self.enabled,
                "gives": ["url", "resource_type", "duration", "transfer_size"],
            },
            "console_logs": {"available": self.console_available, "reason": self.console_reason},
            "http_methods": {"available": self.bidi_available},
            "status_codes": {"available": self.bidi_available},
            "limits": {"max_events": self.max_events},
            "note": (
                "HTTP methods and status codes are reported only when WebDriver BiDi "
                "request handlers are active. Otherwise they stay null."
            ),
        }

    def console(self, limit: int = 25) -> Dict[str, Any]:
        with self._lock:
            return {
                "available": self.console_available,
                "reason": self.console_reason,
                "messages": list(self.console_messages[-max(1, int(limit)):]),
            }

    def shutdown(self) -> None:
        self._handlers.clear()
        with self._lock:
            self._events.clear()


__all__ = ["BrowserNetworkMonitor", "PERFORMANCE_SCRIPT"]
