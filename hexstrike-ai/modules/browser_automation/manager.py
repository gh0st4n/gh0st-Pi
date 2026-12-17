"""Shared Firefox session manager: detection, isolation, limits and cleanup.

One manager serves every agent, so the platform does not start a separate
Firefox instance per agent.
"""

from __future__ import annotations

import logging
import tempfile
import threading
import time
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.browser import BrowserConfig
from core.exceptions import BrowserUnavailable
from integrations.browser import firefox as firefox_backend
from integrations.browser import geckodriver as geckodriver_backend
from integrations.browser import selenium as selenium_backend
from modules.browser_automation.exceptions import BrowserSessionError
from modules.browser_automation.session import BrowserSession

DIAGNOSTIC_TTL = 30.0


class BrowserManager:
    """Owns the WebDriver lifecycle for the whole platform."""

    def __init__(self, settings: Any, config: BrowserConfig, *, logger: Optional[logging.Logger] = None) -> None:
        self.settings = settings
        self.config = config
        self.logger = logger or logging.getLogger("hexstrike.browser")
        self._sessions: Dict[str, BrowserSession] = {}
        self._lock = threading.RLock()
        self._diagnostics: Optional[Dict[str, Any]] = None
        self._diagnostics_at = 0.0

    # -- detection --------------------------------------------------------
    def diagnostics(self, *, refresh: bool = False) -> Dict[str, Any]:
        """Firefox, GeckoDriver and Selenium versions plus compatibility."""
        with self._lock:
            fresh = time.monotonic() - self._diagnostics_at < DIAGNOSTIC_TTL
            if self._diagnostics is not None and fresh and not refresh:
                return dict(self._diagnostics)
        firefox_info = firefox_backend.detect(self.config.firefox.binary_path)
        geckodriver_info = geckodriver_backend.detect(self.config.geckodriver.path)
        selenium_version = selenium_backend.selenium_version()
        compatibility = geckodriver_backend.compatibility(
            firefox_info, geckodriver_info, selenium_version
        )
        diagnostics = {
            "engine": self.config.engine,
            "firefox": {key: value for key, value in firefox_info.items() if key != "parsed"},
            "geckodriver": {
                key: value for key, value in geckodriver_info.items() if key != "parsed"
            },
            "selenium": {
                "version": selenium_version,
                "available": selenium_version is not None,
                "hint": None if selenium_version else "pip install 'selenium>=4.15,<5'",
            },
            "compatibility": compatibility,
            "available": self._ready(firefox_info, geckodriver_info, selenium_version),
            "config": {
                "headless": self.config.firefox.headless,
                "private_mode": self.config.firefox.private_mode,
                "auto_download": self.config.geckodriver.auto_download,
                "isolated_profiles": self.config.session.isolated_profiles,
                "max_sessions": self.config.session.max_sessions,
                "network_monitoring": self.config.network.monitoring,
                "use_webdriver_bidi": self.config.network.use_webdriver_bidi,
                "scope_enforced": self.config.security.restrict_to_authorized_scope,
                "source": self.config.source,
            },
            "sessions_active": len(self._sessions),
        }
        with self._lock:
            self._diagnostics = diagnostics
            self._diagnostics_at = time.monotonic()
        return dict(diagnostics)

    def _ready(self, firefox_info: Dict[str, Any], geckodriver_info: Dict[str, Any],
               selenium_version: Optional[str]) -> bool:
        if not firefox_info.get("found") or selenium_version is None:
            return False
        return bool(geckodriver_info.get("found") or self.config.geckodriver.auto_download)

    def available(self) -> bool:
        return bool(self.diagnostics().get("available"))

    def require_ready(self) -> Dict[str, Any]:
        """Raise `BrowserUnavailable` with a diagnostic message when unusable."""
        diagnostics = self.diagnostics()
        if diagnostics["available"]:
            return diagnostics
        problems = []
        if not diagnostics["selenium"]["available"]:
            problems.append("Selenium WebDriver is not installed")
        if not diagnostics["firefox"]["found"]:
            problems.append("the Firefox executable was not found")
        if (not diagnostics["geckodriver"]["found"]
                and not self.config.geckodriver.auto_download):
            problems.append("GeckoDriver was not found and auto_download is off")
        raise BrowserUnavailable(
            "Browser automation is not available: " + "; ".join(problems) + ".",
            details={
                "diagnostics": diagnostics,
                "hint": (
                    "Install Firefox and GeckoDriver, set their paths in "
                    "config/browser.yaml, then call browser_check again."
                ),
            },
        )

    # -- profiles ---------------------------------------------------------
    def profile_root(self) -> Path:
        configured = (self.config.session.profile_root or "").strip()
        root = Path(configured).expanduser() if configured else (
            Path(getattr(self.settings, "data_dir", Path.cwd())) / "browser_profiles"
        )
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _make_profile(self, session_id: str) -> Optional[Path]:
        if not self.config.session.isolated_profiles:
            return None
        return Path(tempfile.mkdtemp(prefix=f"hexstrike-{session_id}-", dir=str(self.profile_root())))

    # -- sessions ---------------------------------------------------------
    def start_session(
        self,
        *,
        scope: Any = None,
        run_id: str = "",
        artifact_dir: Optional[Path] = None,
        headless: Optional[bool] = None,
        url: str = "",
    ) -> BrowserSession:
        diagnostics = self.require_ready()
        with self._lock:
            self.sweep()
            if len(self._sessions) >= self.config.session.max_sessions:
                raise BrowserSessionError(
                    f"The session limit is {self.config.session.max_sessions}. Stop a session "
                    "with browser_stop before starting another one.",
                    details={"active": sorted(self._sessions)},
                )
            session_id = uuid.uuid4().hex[:12]
            config = self.config
            if headless is not None:
                config = replace(config, firefox=replace(config.firefox, headless=bool(headless)))
            profile_dir = self._make_profile(session_id)
            try:
                driver, meta = selenium_backend.create_driver(
                    config,
                    firefox_path=diagnostics["firefox"]["path"],
                    geckodriver_path=diagnostics["geckodriver"]["path"],
                    profile_dir=profile_dir,
                    bidi_mode=config.network.use_webdriver_bidi if config.network.monitoring else "off",
                )
            except Exception:
                if profile_dir is not None:
                    selenium_backend.clean_profile_dir(profile_dir)
                raise
            artifacts = Path(artifact_dir) if artifact_dir else getattr(
                self.settings, "artifacts_dir", None
            )
            session = BrowserSession(
                session_id,
                driver,
                config=config,
                scope=scope,
                run_id=run_id,
                profile_dir=profile_dir,
                artifact_dir=artifacts,
                metadata={
                    **meta,
                    "firefox_version": diagnostics["firefox"]["version"],
                    "geckodriver_version": diagnostics["geckodriver"]["version"],
                    "selenium_version": diagnostics["selenium"]["version"],
                },
                logger=self.logger,
            )
            self._sessions[session_id] = session
        self.logger.info(
            "browser_session_started",
            extra={
                "event": "browser_session_started",
                "session_id": session_id,
                "headless": config.firefox.headless,
                "profile_isolated": profile_dir is not None,
            },
        )
        if url:
            try:
                session.navigate(url, label="start")
            except Exception:
                with self._lock:
                    self._sessions.pop(session_id, None)
                session.close()
                raise
        return session

    def get_session(self, session_id: str) -> BrowserSession:
        with self._lock:
            session = self._sessions.get(session_id or "")
            if session is None:
                raise BrowserSessionError(
                    f"Unknown browser session: {session_id!r}",
                    details={"active": sorted(self._sessions)},
                )
            if session.closed:
                self._sessions.pop(session_id, None)
                raise BrowserSessionError(
                    f"Browser session {session_id} is already closed",
                    details={"active": sorted(self._sessions)},
                )
            if session.expired():
                self._sessions.pop(session_id, None)
                session.close()
                raise BrowserSessionError(
                    f"Browser session {session_id} expired after "
                    f"{self.config.session.idle_timeout}s of inactivity"
                )
            session.touch()
            return session

    def recover_session(self, session: BrowserSession) -> BrowserSession:
        """Replace a crashed WebDriver with a fresh isolated session."""
        previous = session.id
        self.logger.warning(
            "browser_session_recovered",
            extra={"event": "browser_session_recovered", "session_id": previous},
        )
        try:
            session.close()
        finally:
            with self._lock:
                self._sessions.pop(previous, None)
        replacement = self.start_session(
            scope=session.scope,
            run_id=session.run_id,
            artifact_dir=session.artifact_dir,
        )
        replacement.note(f"Recovered from crashed session {previous}")
        return replacement

    def stop_session(self, session_id: str) -> Dict[str, Any]:
        with self._lock:
            session = self._sessions.pop(session_id or "", None)
        if session is None:
            raise BrowserSessionError(f"Unknown browser session: {session_id!r}")
        outcome = session.close()
        self.logger.info(
            "browser_session_stopped",
            extra={"event": "browser_session_stopped", "session_id": session_id},
        )
        return {"session_id": session_id, **outcome}

    def stop_all(self) -> Dict[str, Any]:
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        results = []
        for session in sessions:
            try:
                results.append({"session_id": session.id, **session.close()})
            except Exception as exc:
                results.append({"session_id": session.id, "closed": False,
                                "error": f"{type(exc).__name__}: {exc}"})
        return {"closed": len(results), "sessions": results}

    def sweep(self) -> List[str]:
        """Close idle sessions and return their ids."""
        expired: List[BrowserSession] = []
        with self._lock:
            for session_id, session in list(self._sessions.items()):
                if session.closed or session.expired():
                    expired.append(self._sessions.pop(session_id))
        for session in expired:
            try:
                session.close()
            except Exception:
                continue
        return [session.id for session in expired]

    def sessions(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [session.info() for session in self._sessions.values()]

    def health(self) -> Dict[str, Any]:
        diagnostics = self.diagnostics()
        return {
            "available": diagnostics["available"],
            "engine": self.config.engine,
            "compatibility": diagnostics["compatibility"],
            "firefox": diagnostics["firefox"]["version"],
            "geckodriver": diagnostics["geckodriver"]["version"],
            "selenium": diagnostics["selenium"]["version"],
            "sessions_active": len(self._sessions),
            "max_sessions": self.config.session.max_sessions,
            "sessions": self.sessions(),
        }


__all__ = ["BrowserManager"]
