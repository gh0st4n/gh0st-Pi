"""Browser automation domain module.

It owns the shared browser service and turns browser observations into evidence
backed findings. The engine, the WebDriver and the analysis code stay separate:
`integrations/browser/` drives Firefox, `modules/browser_automation/*` analyses
the result, and this module connects both to agents.
"""

from __future__ import annotations

import json
import random
import string
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config import get_browser_config, get_settings
from core import approval as approval_gate
from core.context import AnalysisContext, Evidence, Finding, Severity
from core.exceptions import HexStrikeError
from modules.base import ModuleResult, SecurityModule, Timer
from modules.browser_automation.exceptions import BrowserSessionError, BrowserUnavailable
from modules.browser_automation.manager import BrowserManager
from modules.browser_automation.schemas import operation_metadata
from modules.browser_automation.tools import BrowserToolset

MAX_EVIDENCE_EVENTS = 100


def _marker(length: int = 8) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=length))


class BrowserAutomationModule(SecurityModule):
    name = "browser_automation"
    description = (
        "Firefox driven web reconnaissance, form interaction, DOM inspection and "
        "client-side security analysis with screenshot and DOM evidence."
    )
    requires_tools = ()

    def __init__(self, engine: Any, settings: Any = None, logger: Any = None, *,
                 manager: Optional[BrowserManager] = None, config: Any = None) -> None:
        super().__init__(engine, logger)
        self.settings = settings or get_settings()
        self.config = config or get_browser_config(self.settings)
        self.manager = manager or BrowserManager(self.settings, self.config, logger=self.logger)
        self.tools = BrowserToolset(self)

    # -- discovery --------------------------------------------------------
    def metadata(self) -> Dict[str, Any]:
        base = super().metadata()
        base.update({
            "engine": "firefox",
            "webdriver": "geckodriver",
            "framework": "selenium",
            "available": self.manager.available(),
            "operations": [spec["name"] for spec in operation_metadata()],
            "config_source": self.config.source,
        })
        return base

    def check(self, context: AnalysisContext, options: Optional[Dict[str, Any]] = None) -> ModuleResult:
        timer = Timer()
        with timer:
            result = ModuleResult(module=self.name)
            diagnostics = self.manager.diagnostics(refresh=True)
            result.data = {
                "diagnostics": diagnostics,
                "sessions": self.manager.sessions(),
                "operations": operation_metadata(),
                "limitations": [
                    "Firefox and GeckoDriver must be installed; nothing is downloaded unless "
                    "geckodriver.auto_download is true in config/browser.yaml.",
                    "HTTP methods and status codes need WebDriver BiDi. Without it the "
                    "performance timeline gives resource URLs only.",
                ],
            }
            if not diagnostics.get("available"):
                result.errors.append(
                    "Browser automation is not available in this environment; see "
                    "diagnostics.firefox, diagnostics.geckodriver and diagnostics.selenium."
                )
            result.duration = timer.elapsed
            return self.record(context, result)

    # -- sessions ---------------------------------------------------------
    def open_session(self, context: AnalysisContext, options: Optional[Dict[str, Any]] = None,
                     url: str = "") -> Tuple[Any, bool]:
        """Reuse the run session when it is healthy, otherwise start a new one."""
        return self._ensure_session(context, dict(options or {}), url)

    def _ensure_session(self, context: AnalysisContext, options: Dict[str, Any],
                        url: str = "") -> Tuple[Any, bool]:
        requested = str(options.get("session_id") or context.metadata.get("browser_session_id") or "")
        if requested:
            try:
                session = self.manager.get_session(requested)
                if session.health()["ok"]:
                    if url:
                        session.navigate(url, label="resume")
                    return session, False
                self.logger.warning(
                    "browser_session_unhealthy",
                    extra={"event": "browser_session_unhealthy", "session_id": requested},
                )
                session = self.manager.recover_session(session)
                context.metadata["browser_session_id"] = session.id
                if url:
                    session.navigate(url, label="resume")
                return session, True
            except BrowserSessionError as exc:
                context.note(f"Starting a new browser session: {exc.message}")
        session = self.manager.start_session(
            scope=context.scope,
            run_id=context.run_id,
            artifact_dir=getattr(context.settings or self.settings, "artifacts_dir", None),
        )
        context.metadata["browser_session_id"] = session.id
        if url:
            session.navigate(url, label="start")
        return session, True

    def _release(self, context: AnalysisContext, session: Any, options: Dict[str, Any],
                 created: bool) -> Dict[str, Any]:
        if session is None:
            return {}
        if options.get("keep_session") or not created:
            return {"session_id": session.id, "kept": True}
        return self.close_session(context, session.id)

    def close_session(self, context: Optional[AnalysisContext] = None,
                      session_id: str = "") -> Dict[str, Any]:
        target = session_id or (context.metadata.get("browser_session_id") if context else "")
        if not target:
            return {"closed": False, "reason": "no session to close"}
        try:
            outcome = self.manager.stop_session(target)
        except BrowserSessionError as exc:
            if context is not None:
                context.note(exc.message)
            return {"closed": False, "reason": exc.message}
        if context is not None and context.metadata.get("browser_session_id") == target:
            context.metadata.pop("browser_session_id", None)
        return outcome

    def close_all(self, context: Optional[AnalysisContext] = None) -> ModuleResult:
        result = ModuleResult(module=self.name)
        result.data = self.manager.stop_all()
        if context is not None:
            context.metadata.pop("browser_session_id", None)
            return self.record(context, result)
        return result

    # -- operations -------------------------------------------------------
    def run_operation(self, context: AnalysisContext, operation: str,
                      params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Single entry point used by the API, MCP and the agents."""
        return self.tools.run(operation, params or {}, context=context)

    def start(self, context: AnalysisContext, options: Optional[Dict[str, Any]] = None) -> ModuleResult:
        options = dict(options or {})
        result = ModuleResult(module=self.name)
        try:
            session, _ = self._ensure_session(context, options, options.get("url", ""))
            result.data = {
                "session": session.info(),
                "environment": session.metadata,
                "network_capabilities": session.monitor.capabilities(),
            }
        except HexStrikeError as exc:
            result.success = False
            result.errors.append(exc.message)
            result.data = {"error": exc.to_dict()}
        return self.record(context, result)

    def stop(self, context: AnalysisContext, options: Optional[Dict[str, Any]] = None) -> ModuleResult:
        options = dict(options or {})
        result = ModuleResult(module=self.name)
        result.data = self.close_session(context, str(options.get("session_id") or ""))
        return self.record(context, result)

    # -- evidence ---------------------------------------------------------
    def _collect_evidence(self, context: AnalysisContext, session: Any, label: str = "page",
                          *, screenshot: bool = True) -> Dict[str, Any]:
        settings = context.settings or self.settings
        settings.ensure_dirs()
        artifacts: Dict[str, str] = {}
        if screenshot:
            try:
                shot = session.controller.screenshot()
                artifacts["screenshot"] = context.add_artifact(shot["path"])
            except Exception as exc:  # a missing screenshot must not void the run
                context.note(f"Screenshot failed: {type(exc).__name__}: {exc}")
        dom = session.inspector.html(max_chars=200_000)
        html_path = settings.artifacts_dir / f"{context.run_id}-{session.id}-{label}-dom.html"
        html_path.write_text(dom["html"], encoding="utf-8")
        artifacts["dom_snapshot"] = context.add_artifact(html_path)
        evidence = {
            "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "label": label,
            "url": dom.get("url"),
            "page": session.page_info(),
            "navigation_history": session.history_entries(50),
            "network": {
                "capabilities": session.monitor.capabilities(),
                "summary": session.monitor.summary(),
                "events": session.monitor.events(limit=MAX_EVIDENCE_EVENTS),
            },
            "console": session.monitor.console(limit=25),
            "cookies": session.cookies(include_values=False)["cookies"],
            "storage": session.storage("both", limit=25),
            "dom_summary": session.inspector.dom_summary(),
            "environment": {
                "session": session.info(),
                "browser": session.metadata,
                "config": {
                    "engine": self.config.engine,
                    "headless": session.config.firefox.headless,
                    "private_mode": session.config.firefox.private_mode,
                    "isolated_profile": session.profile_dir is not None,
                },
            },
            "artifacts": artifacts,
        }
        json_path = settings.artifacts_dir / f"{context.run_id}-{session.id}-{label}-evidence.json"
        json_path.write_text(json.dumps(evidence, indent=2, default=str), encoding="utf-8")
        artifacts["evidence"] = context.add_artifact(json_path)
        evidence["artifacts"] = artifacts
        return {"artifacts": artifacts, "evidence": evidence}

    # -- workflows --------------------------------------------------------
    def recon(self, context: AnalysisContext, target: str,
              options: Optional[Dict[str, Any]] = None) -> ModuleResult:
        options = dict(options or {})
        timer = Timer()
        with timer:
            result = ModuleResult(module=self.name)
            self.enforce_scope(context, target)
            session: Any = None
            created = False
            try:
                session, created = self._ensure_session(context, options, target)
                inspector = session.inspector
                data: Dict[str, Any] = {
                    "target": target,
                    "session_id": session.id,
                    "page": session.page_info(),
                    "dom": inspector.dom_summary(),
                    "links": inspector.links(
                        limit=int(options.get("max_links", 200)),
                        same_origin_only=bool(options.get("same_origin_only", False)),
                    ),
                    "forms": inspector.forms(limit=int(options.get("max_forms", 25))),
                    "inputs": inspector.inputs(limit=int(options.get("max_inputs", 100))),
                    "meta": inspector.meta_tags(),
                    "scripts": inspector.scripts(),
                    "stylesheets": inspector.stylesheets(),
                    "technologies": inspector.technologies(),
                    "robots": inspector.robots(),
                    "sitemap": inspector.sitemap(),
                    "network": session.monitor.summary(),
                }
                data["endpoints"] = sorted(self._endpoint_candidates(data))
                data["evidence"] = self._collect_evidence(
                    context, session, label="recon",
                    screenshot=bool(options.get("screenshot", True)),
                )
                result.findings.extend(self._recon_findings(context, target, data))
                result.data = data
            except Exception as exc:
                result.success = False
                result.errors.append(f"{type(exc).__name__}: {getattr(exc, 'message', exc)}")
                result.data = {"target": target, "session_id": getattr(session, "id", None)}
            finally:
                if session is not None:
                    result.data["session"] = self._release(context, session, options, created)
            result.duration = timer.elapsed
            return self.record(context, result)

    def analyze(self, context: AnalysisContext, target: str,
                options: Optional[Dict[str, Any]] = None) -> ModuleResult:
        options = dict(options or {})
        timer = Timer()
        with timer:
            result = ModuleResult(module=self.name)
            self.enforce_scope(context, target)
            session: Any = None
            created = False
            try:
                active = bool(options.get("active"))
                if active:
                    approval_gate.require(
                        context.settings or self.settings, context.approval,
                        approval_gate.ACTIVE_TESTING,
                    )
                session, created = self._ensure_session(context, options, target)
                marker = _marker() if active else ""
                analysis = session.analyzer.analyze(active=active, marker=marker)
                evidence = self._collect_evidence(context, session, label="analysis")
                result.findings.extend(analysis["findings"])
                result.findings.append(self._evidence_finding(context, target, evidence))
                result.data = {
                    "target": target,
                    "session_id": session.id,
                    "checks": analysis["data"],
                    "evidence": evidence["artifacts"],
                    "observed_endpoints": self._observed_endpoints(session),
                    "actions": self._action_log(session, options),
                    "limitations": [
                        "Findings from browser observation stay unverified until a tester "
                        "reproduces them.",
                        "Exploitation, data changes and destructive steps need human approval.",
                        "HTTP methods and status codes are available only with WebDriver BiDi.",
                    ],
                }
            except Exception as exc:
                result.success = False
                result.errors.append(f"{type(exc).__name__}: {getattr(exc, 'message', exc)}")
                result.data = {"target": target, "session_id": getattr(session, "id", None)}
            finally:
                if session is not None:
                    result.data["session"] = self._release(context, session, options, created)
            result.duration = timer.elapsed
            return self.record(context, result)

    def interact(self, context: AnalysisContext,
                 options: Optional[Dict[str, Any]] = None) -> ModuleResult:
        """Run a list of requested browser steps through the validated toolset."""
        options = dict(options or {})
        timer = Timer()
        with timer:
            result = ModuleResult(module=self.name)
            target = str(options.get("target") or context.target or "")
            if target:
                self.enforce_scope(context, target)
            session: Any = None
            created = False
            steps = options.get("steps") or []
            if not isinstance(steps, list) or not steps:
                result.success = False
                result.errors.append(
                    "options.steps must be a non-empty list of {action, ...} objects"
                )
                result.duration = timer.elapsed
                return self.record(context, result)
            try:
                session, created = self._ensure_session(context, options, target)
                outcomes: List[Dict[str, Any]] = []
                for index, step in enumerate(steps[:50]):
                    if not isinstance(step, dict):
                        outcomes.append({"index": index, "status": "rejected",
                                         "error": "step must be an object"})
                        continue
                    action = str(step.get("action") or "")
                    operation = action if action.startswith("browser_") else f"browser_{action}"
                    params = {key: value for key, value in step.items() if key != "action"}
                    outcome = self.tools.run(
                        operation, params, context=context, session_id=session.id
                    )
                    outcomes.append({"index": index, **outcome})
                    if not outcome["success"]:
                        break
                result.data = {
                    "steps_requested": len(steps),
                    "steps_run": len(outcomes),
                    "steps": outcomes,
                    "evidence": self._collect_evidence(
                        context, session, label="interaction",
                        screenshot=bool(options.get("screenshot", True)),
                    )["artifacts"],
                }
                if outcomes and not outcomes[-1]["success"]:
                    result.errors.append(
                        f"Step {outcomes[-1]['index']} failed: "
                        f"{outcomes[-1]['error']['message']}"
                    )
            except Exception as exc:
                result.success = False
                result.errors.append(f"{type(exc).__name__}: {getattr(exc, 'message', exc)}")
            finally:
                if session is not None:
                    result.data.setdefault("session", self._release(
                        context, session, options, created
                    ))
            result.duration = timer.elapsed
            return self.record(context, result)

    # -- helpers ----------------------------------------------------------
    @staticmethod
    def _endpoint_candidates(data: Dict[str, Any]) -> set:
        from urllib.parse import urlparse

        base = urlparse(str((data.get("page") or {}).get("url") or ""))
        origin = f"{base.scheme}://{base.netloc}"
        found = set()
        for link in (data.get("links") or {}).get("links", []):
            href = link.get("href") or ""
            if href.startswith(origin):
                found.add(urlparse(href).path or "/")
            elif href.startswith("/"):
                found.add(urlparse(href).path or "/")
        for form in (data.get("forms") or {}).get("forms", []):
            action = form.get("action") or ""
            if action.startswith(origin):
                found.add(urlparse(action).path or "/")
        for resource in (data.get("scripts") or {}).get("external", []):
            if str(resource).startswith(origin):
                found.add(urlparse(str(resource)).path or "/")
        for path in (data.get("robots") or {}).get("disallow", []):
            found.add(str(path))
        for path in (data.get("sitemap") or {}).get("urls", []):
            found.add(urlparse(str(path)).path or "/")
        return {path for path in found if path} if found else set()

    def _recon_findings(self, context: AnalysisContext, target: str,
                        data: Dict[str, Any]) -> List[Finding]:
        findings: List[Finding] = []
        robots = data.get("robots") or {}
        disallow = robots.get("disallow") or []
        sitemap_urls = (data.get("sitemap") or {}).get("urls") or []
        if disallow or sitemap_urls:
            findings.append(Finding(
                title="Robots.txt or sitemap discloses paths",
                severity=Severity.INFO,
                module=self.name,
                target=target,
                description=(
                    "The published robots.txt/sitemap lists paths that are worth reviewing. "
                    "A listing is not an exposure by itself."
                ),
                confidence=0.6,
                evidence=[Evidence(
                    "browser_recon", "robots.txt and sitemap entries",
                    {"robots_disallow": disallow[:20], "sitemap_urls": sitemap_urls[:20],
                     "robots_status": robots.get("status_code")}, "firefox",
                )],
                metadata={"location": target},
            ))
        technologies = data.get("technologies") or {}
        signals = technologies.get("framework_signals") or []
        if signals or technologies.get("server") or technologies.get("powered_by"):
            findings.append(Finding(
                title="Technology fingerprint observed",
                severity=Severity.INFO,
                module=self.name,
                target=target,
                description=(
                    "The rendered page and its HTTP headers advertise the stack below. "
                    "Version banners help an attacker pick known issues."
                ),
                confidence=0.7,
                evidence=[Evidence(
                    "browser_fingerprint", "Framework and server signals",
                    {"framework_signals": signals, "server": technologies.get("server"),
                     "powered_by": technologies.get("powered_by"),
                     "script_keywords": technologies.get("script_keywords"),
                     "generator": technologies.get("generator_meta")}, "firefox",
                )],
                metadata={"location": target},
            ))
        return findings

    def _evidence_finding(self, context: AnalysisContext, target: str,
                          evidence: Dict[str, Any]) -> Finding:
        artifacts = evidence["artifacts"]
        snapshot = evidence["evidence"]
        return Finding(
            title="Browser evidence collected",
            severity=Severity.INFO,
            module=self.name,
            target=target,
            description=(
                "Screenshot, DOM snapshot, navigation history and browser metadata were "
                "saved for this page so every finding can be reproduced."
            ),
            confidence=0.9,
            evidence=[Evidence(
                "browser_artifact", "Evidence files for this page",
                {"artifacts": artifacts,
                 "url": snapshot.get("url"),
                 "collected_at": snapshot.get("collected_at"),
                 "navigation_entries": len(snapshot.get("navigation_history") or []),
                 "network_events": len((snapshot.get("network") or {}).get("events") or [])},
                "firefox",
            )],
            metadata={"location": target},
        )

    @staticmethod
    def _observed_endpoints(session: Any, limit: int = 200) -> List[str]:
        """Paths the page requested or links to. Evidence, not a claim."""
        from urllib.parse import urlparse

        paths = set()
        try:
            for event in session.monitor.events(limit=limit):
                path = urlparse(str(event.get("url") or "")).path
                if path:
                    paths.add(path)
        except Exception:
            pass
        try:
            for link in session.inspector.links(limit=limit).get("links", []):
                path = urlparse(str(link.get("href") or "")).path
                if path:
                    paths.add(path)
        except Exception:
            pass
        return sorted(path for path in paths if path and path != "/")[:limit]

    @staticmethod
    def _action_log(session: Any, options: Dict[str, Any]) -> List[Dict[str, Any]]:
        return list(session.history[-25:])


__all__ = ["BrowserAutomationModule"]
