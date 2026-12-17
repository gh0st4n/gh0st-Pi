"""Startup and shutdown hooks for the platform."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List

from core.exceptions import LifecycleError

Hook = Callable[[Any], None]


class Lifecycle:
    """Registers hooks and runs them once, in order."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger("hexstrike.lifecycle")
        self._startup: List[tuple[str, Hook]] = []
        self._shutdown: List[tuple[str, Hook]] = []
        self.started = False
        self.stopped = False

    def on_startup(self, name: str, hook: Hook) -> None:
        self._startup.append((name, hook))

    def on_shutdown(self, name: str, hook: Hook) -> None:
        self._shutdown.append((name, hook))

    def startup(self, container: Any) -> Dict[str, str]:
        if self.started:
            return {}
        results: Dict[str, str] = {}
        for name, hook in self._startup:
            try:
                hook(container)
                results[name] = "ok"
            except Exception as exc:
                results[name] = f"error: {exc}"
                self.logger.error(
                    "startup_hook_failed",
                    extra={"event": "startup_hook_failed", "hook": name, "error": str(exc)},
                )
                raise LifecycleError(f"Startup hook '{name}' failed: {exc}") from exc
        self.started = True
        return results

    def shutdown(self) -> Dict[str, str]:
        if self.stopped:
            return {}
        results: Dict[str, str] = {}
        for name, hook in reversed(self._shutdown):
            try:
                hook(None)
                results[name] = "ok"
            except Exception as exc:
                results[name] = f"error: {exc}"
                self.logger.warning(
                    "shutdown_hook_failed",
                    extra={"event": "shutdown_hook_failed", "hook": name, "error": str(exc)},
                )
        self.stopped = True
        return results
