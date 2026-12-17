"""Bug bounty workflow: scope management, recon, web checks and duplicate detection."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from core import approval as approval_gate
from core.context import AnalysisContext, Severity
from core.scope import Scope, ScopeEnforcer
from modules.base import ModuleResult, SecurityModule, Timer
from modules.reconnaissance.module import ReconnaissanceModule
from modules.web_security.module import WebSecurityModule


class FindingsIndex:
    """Persistent fingerprint index to detect duplicates between assessments."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()

    def _load(self) -> Dict[str, Dict[str, Any]]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def seen(self, fingerprints: List[str]) -> List[str]:
        with self._lock:
            store = self._load()
            return [fingerprint for fingerprint in fingerprints if fingerprint in store]

    def remember(self, entries: Dict[str, Dict[str, Any]]) -> None:
        if not entries:
            return
        with self._lock:
            store = self._load()
            store.update(entries)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(store, indent=2), encoding="utf-8")


class BugBountyModule(SecurityModule):
    name = "bug_bounty"
    description = "Scope enforcement, asset discovery, web assessment and deduplication."
    requires_tools = ("nmap",)

    def __init__(self, engine, recon: ReconnaissanceModule, web: WebSecurityModule, settings, logger=None):
        super().__init__(engine, logger)
        self.recon = recon
        self.web = web
        self.settings = settings
        self.index = FindingsIndex(settings.data_dir / "known_findings.json")

    def load_scope(self, scope_doc: Optional[Dict[str, Any]] = None,
                   scope_file: Optional[str] = None) -> Scope:
        if scope_doc:
            return Scope.from_dict(scope_doc)
        if scope_file:
            return Scope.from_file(Path(scope_file))
        return Scope.from_dict({})

    def run(
        self,
        context: AnalysisContext,
        target: str,
        options: Optional[Dict[str, Any]] = None,
    ) -> ModuleResult:
        options = options or {}
        timer = Timer()
        with timer:
            result = ModuleResult(module=self.name)
            scope_doc = options.get("scope") or {}
            scope = self.load_scope(scope_doc, options.get("scope_file"))
            enforcer = ScopeEnforcer.from_settings(self.settings)
            if scope.entries:
                enforcer.scope = scope.combine(enforcer.scope) if enforcer.scope else scope
                enforcer.mode = "allowlist"
            context.scope = enforcer
            context.metadata["scope_note"] = (
                f"{len(scope.entries)} explicit scope rule(s) loaded" if scope.entries
                else "No scope document supplied; platform policy applies"
            )
            allowed, reason = enforcer.check(target)
            if not allowed:
                result.success = False
                result.errors.append(reason)
                result.data = {"target": target, "in_scope": False, "scope_reason": reason}
                result.duration = timer.elapsed
                return self.record(context, result)

            data: Dict[str, Any] = {
                "target": target,
                "in_scope": True,
                "scope_reason": reason,
                "phases": {},
            }
            passive = self.recon.passive(context, target, options)
            data["phases"]["passive_recon"] = {"success": passive.success, "data": passive.data,
                                               "errors": passive.errors}
            web_result = self.web.analyze(context, target, {"timeout": options.get("timeout", 15)})
            data["phases"]["web"] = {"success": web_result.success,
                                     "checks": web_result.data.get("checks", {}),
                                     "errors": web_result.errors}

            if options.get("active"):
                approval_gate.require(context.settings, context.approval, approval_gate.ACTIVE_TESTING)
                active = self.recon.active(context, target, options)
                data["phases"]["active_recon"] = {"success": active.success,
                                                  "open_ports": active.data.get("open_ports", []),
                                                  "errors": active.errors}
                web_active = self.web.analyze(
                    context, target, {"active": True, "timeout": options.get("timeout", 15)}
                )
                data["phases"]["web_active"] = {"success": web_active.success,
                                                "checks": web_active.data.get("checks", {}),
                                                "errors": web_active.errors}
            else:
                data["phases"]["active"] = "skipped: active testing needs approval and options.active=true"

            fingerprints = [finding.fingerprint for finding in context.findings]
            duplicates = self.index.seen(fingerprints)
            self.index.remember(
                {
                    f.fingerprint: {"title": f.title, "target": f.target, "module": f.module}
                    for f in context.findings
                    if f.fingerprint not in duplicates
                }
            )
            data["duplicate_fingerprints"] = duplicates
            data["severity_counts"] = {
                severity.value: len(context.findings_by_severity(severity)) for severity in Severity
            }
            data["next_steps"] = self._next_steps(context, duplicates)
            result.data = data
            result.duration = timer.elapsed
            return self.record(context, result)

    @staticmethod
    def _next_steps(context: AnalysisContext, duplicates: List[str]) -> List[str]:
        steps = []
        if duplicates:
            steps.append(
                f"{len(duplicates)} finding(s) match earlier assessments; check for duplicates before reporting."
            )
        unverified = [f for f in context.findings if f.status == "unverified"]
        if unverified:
            steps.append(f"Reproduce and capture proof for {len(unverified)} unverified finding(s).")
        if not context.findings:
            steps.append("No findings yet. Expand scope with approved active testing or authenticated checks.")
        return steps
