"""Base AI agent: shared context, tool whitelist, evidence based results."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from core.context import AnalysisContext, Finding
from core.exceptions import (
    ApprovalRequired,
    HexStrikeError,
    RouterError,
    ScopeViolation,
    ValidationError,
)
from services.shared_router import SharedRouter

# Agent domain -> shared Task Router category. The router owns model, tier and
# fallback decisions; agents only name the kind of task.
AGENT_ROUTER_CATEGORY = {
    "reconnaissance": "reconnaissance",
    "web_security": "web_security",
    "api_security": "api_security",
    "bug_bounty": "web_security",
    "browser_automation": "browser_automation",
    "reverse_engineering": "reverse_engineering",
    "exploit_research": "reverse_engineering",
    "vulnerability_research": "vulnerability_research",
    "reporting": "general_chat",
}

AI_SYSTEM_PROMPT = (
    "You are the analysis assistant inside HexStrike AI, part of gh0st-Pi. "
    "Summarize the run in concise Indonesian. Base every statement on the JSON "
    "evidence. Do not invent findings. Do not claim exploitation. Keep unverified "
    "findings unverified. List concrete next checks and mention missing tools or errors."
)


@dataclass
class AgentResult:
    agent: str
    status: str = "completed"  # completed | failed | rejected | needs_approval | skipped
    findings_total: int = 0
    new_findings: List[Finding] = field(default_factory=list)
    confidence: float = 0.0
    data: Dict[str, Any] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)
    next_actions: List[str] = field(default_factory=list)
    duration: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "agent": self.agent,
            "status": self.status,
            "findings_total": self.findings_total,
            "new_findings": [f.to_dict() for f in self.new_findings],
            "confidence": round(self.confidence, 2),
            "duration": round(self.duration, 3),
            "data": self.data,
            "errors": self.errors,
            "next_actions": self.next_actions,
        }


class BaseAgent:
    """Specialized workflow. Agents coordinate modules, they do not run tools."""

    name: str = ""
    domain: str = ""
    description: str = ""
    allowed_tools: tuple = ()
    module_names: tuple = ()

    def __init__(self, modules: Dict[str, Any], settings, *, reporter=None,
                 logger: Optional[logging.Logger] = None) -> None:
        self.modules = modules
        self.settings = settings
        self.reporter = reporter
        self.logger = logger or logging.getLogger(f"hexstrike.agents.{self.name or 'base'}")

    def execute(self, context: AnalysisContext, options: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    def browser_module(self):
        """The shared browser service, when the platform registered it."""
        return self.modules.get("browser_automation")

    def run_browser_recon(self, context: AnalysisContext, target: str,
                          options: Dict[str, Any]) -> Dict[str, Any]:
        """Optional browser reconnaissance for a domain agent."""
        module = self.browser_module()
        if module is None:
            return {"error": "the browser_automation module is not registered"}
        try:
            result = module.recon(context, target, {**dict(options), "keep_session": False})
        except HexStrikeError as exc:
            return {"error": exc.message, "type": type(exc).__name__}
        return self._browser_payload(result)

    def run_browser_analysis(self, context: AnalysisContext, target: str,
                             options: Dict[str, Any]) -> Dict[str, Any]:
        """Optional browser security analysis for a domain agent."""
        module = self.browser_module()
        if module is None:
            return {"error": "the browser_automation module is not registered"}
        try:
            result = module.analyze(context, target, {**dict(options), "keep_session": False})
        except HexStrikeError as exc:
            return {"error": exc.message, "type": type(exc).__name__}
        return self._browser_payload(result)

    @staticmethod
    def _browser_payload(result: Any) -> Dict[str, Any]:
        """Uniform browser result for domain agents; failures carry a message."""
        errors = list(getattr(result, "errors", []) or [])
        payload: Dict[str, Any] = {
            "success": bool(getattr(result, "success", False)),
            "data": getattr(result, "data", {}) or {},
            "errors": errors,
        }
        if not payload["success"]:
            payload["error"] = "; ".join(errors) or "browser automation failed"
        return payload

    @staticmethod
    def _ai_config(options: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Return AI options when the caller asked for shared-router analysis."""
        raw = options.get("ai")
        if raw is True:
            return {}
        if isinstance(raw, dict):
            return dict(raw)
        return None

    def _ai_summary(self, context: AnalysisContext, data: Dict[str, Any]) -> str:
        excerpt = json.dumps(data, ensure_ascii=False, default=str)
        if len(excerpt) > 6000:
            excerpt = excerpt[:6000] + " ...(truncated)"
        summary = {
            "agent": self.name,
            "domain": self.domain,
            "target": context.target,
            "findings": [
                {
                    "title": finding.title,
                    "severity": finding.severity.value,
                    "module": finding.module,
                    "target": finding.target,
                    "confidence": finding.confidence,
                    "status": finding.status,
                    "description": (finding.description or "")[:300],
                }
                for finding in context.findings[:20]
            ],
            "tools": [
                {"tool": record.tool, "success": record.success}
                for record in context.tool_records[:30]
            ],
            "notes": list(context.notes[:20]),
            "result": excerpt,
        }
        text = json.dumps(summary, ensure_ascii=False, default=str)
        for secret in getattr(self.settings, "secret_values", ()) or ():
            if secret and len(secret) >= 4:
                text = text.replace(secret, "***")
        return text

    def ai_analyze(
        self,
        context: AnalysisContext,
        options: Dict[str, Any],
        data: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """Ask the shared gh0st-Pi Task Router for an analysis of this run."""
        config = self._ai_config(options)
        if config is None:
            return None
        category = str(config.get("category") or AGENT_ROUTER_CATEGORY.get(self.domain, ""))
        try:
            client = SharedRouter(
                getattr(self.settings, "router_endpoint", "http://127.0.0.1:8090/v1"),
                timeout=int(config.get("timeout") or getattr(self.settings, "router_timeout", 180)),
            )
            reply = client.complete(
                system=str(config.get("system") or AI_SYSTEM_PROMPT),
                user=self._ai_summary(context, data),
                category=category,
                local_only=bool(config.get("local_only") or options.get("ai_local_only")),
                max_tokens=config.get("max_tokens"),
                temperature=config.get("temperature"),
            )
        except RouterError as exc:
            context.note(f"AI analysis skipped: {exc.message}")
            return {"available": False, "error": exc.message}
        except Exception as exc:  # AI analysis must never fail the agent run
            message = f"{type(exc).__name__}: {exc}"
            context.note(f"AI analysis skipped: {message}")
            return {"available": False, "error": message}
        return {
            "available": True,
            "content": reply.content,
            "model": reply.model,
            "tier": reply.tier,
            "provider": reply.provider,
            "category": reply.category or category,
        }

    def run(self, context: AnalysisContext, options: Optional[Dict[str, Any]] = None) -> AgentResult:
        options = dict(options or {})
        if self.allowed_tools and context.allowed_tools is None:
            context.allowed_tools = frozenset(self.allowed_tools)
        seen = {finding.fingerprint for finding in context.findings}
        started = time.monotonic()
        status = "completed"
        errors: List[str] = []
        next_actions: List[str] = []
        data: Dict[str, Any] = {}
        try:
            payload = self.execute(context, options) or {}
            status = str(payload.pop("status", "completed"))
            errors = list(payload.pop("errors", []) or [])
            next_actions = list(payload.pop("next_actions", []) or [])
            data = payload
        except ApprovalRequired as exc:
            status, errors = "needs_approval", [exc.message]
        except ScopeViolation as exc:
            status, errors = "rejected", [exc.message]
        except ValidationError as exc:
            status, errors = "rejected", [exc.message]
        except HexStrikeError as exc:
            status, errors = "failed", [exc.message]
        except Exception as exc:  # never hide an agent crash
            status, errors = "failed", [f"{type(exc).__name__}: {exc}"]
            self.logger.exception("agent_crashed", extra={"event": "agent_crashed", "agent": self.name})

        new_findings = [f for f in context.findings if f.fingerprint not in seen]
        confidence = (
            round(sum(f.confidence for f in new_findings) / len(new_findings), 2)
            if new_findings else 0.0
        )
        if status == "completed" and self._ai_config(options) is not None:
            analysis = self.ai_analyze(
                context,
                options,
                {**data, "status": status, "new_findings": len(new_findings)},
            )
            if analysis is not None:
                data["ai_analysis"] = analysis
        result = AgentResult(
            agent=self.name,
            status=status,
            findings_total=len(context.findings),
            new_findings=new_findings,
            confidence=confidence,
            data=data,
            errors=errors,
            next_actions=next_actions,
            duration=time.monotonic() - started,
        )
        context.record_module(f"agent:{self.name}", {
            "status": result.status,
            "findings": len(new_findings),
            "errors": errors,
            "duration": round(result.duration, 3),
        })
        self.logger.info(
            "agent_finished",
            extra={
                "event": "agent_finished",
                "agent": self.name,
                "status": status,
                "findings": len(new_findings),
                "duration": round(result.duration, 3),
            },
        )
        return result

    def metadata(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "domain": self.domain,
            "description": self.description,
            "modules": list(self.module_names),
            "allowed_tools": list(self.allowed_tools),
        }
