"""Platform assembly: settings, engine, modules and agents in one container."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

from agents import AgentResult, build_agents
from config import get_settings
from core import approval as approval_gate
from core.context import AnalysisContext
from core.engine import ExecutionEngine
from core.lifecycle import Lifecycle
from core.orchestrator import Orchestrator
from core.registry import ModuleRegistry, ToolRegistry
from core.scope import ScopeEnforcer
from integrations import build_tool_registry
from modules.api_security import APISecurityModule
from modules.browser_automation import BrowserAutomationModule
from modules.bug_bounty import BugBountyModule
from modules.exploit_research import ExploitResearchModule
from modules.reconnaissance import ReconnaissanceModule
from modules.reverse_engineering import BinaryAnalysisModule
from modules.vulnerability_research import VulnerabilityResearchModule
from modules.web_security import WebSecurityModule
from services.cache import TTLCache
from services.logging import setup_logging
from services.process_manager import ProcessManager
from services.reporting import ReportGenerator
from services.run_store import RunStore


@dataclass
class Platform:
    settings: Any
    tools: ToolRegistry
    engine: ExecutionEngine
    modules: ModuleRegistry
    agents: Dict[str, Any]
    reporter: ReportGenerator
    runs: RunStore
    lifecycle: Lifecycle = field(default_factory=Lifecycle)
    orchestrator: Orchestrator = field(default_factory=Orchestrator)
    logger: logging.Logger = field(default_factory=lambda: logging.getLogger("hexstrike"))

    def create_context(
        self,
        target: str = "",
        *,
        options: Optional[Dict[str, Any]] = None,
        allowed_tools: Optional[Tuple[str, ...]] = None,
        approval_token: Optional[str] = None,
        run_id: Optional[str] = None,
    ) -> AnalysisContext:
        options = options or {}
        required_actions = set(options.get("approvals") or [])
        if options.get("active") or options.get("rate_limit"):
            required_actions.add(approval_gate.ACTIVE_TESTING)
        if options.get("run_gdb") or options.get("execute_poc"):
            required_actions.add(approval_gate.EXPLOIT_EXECUTION)
        state = approval_gate.NO_APPROVAL
        if required_actions:
            state = approval_gate.grant(self.settings, approval_token, required_actions)
        return AnalysisContext(
            target=target,
            settings=self.settings,
            scope=ScopeEnforcer.from_settings(self.settings),
            allowed_tools=allowed_tools,
            run_id=run_id,
            metadata={"options": {k: v for k, v in options.items() if k != "jwt"}},
        )

    def run_agent(
        self,
        name: str,
        target: str = "",
        *,
        options: Optional[Dict[str, Any]] = None,
        approval_token: Optional[str] = None,
        context: Optional[AnalysisContext] = None,
    ) -> Tuple[AnalysisContext, AgentResult]:
        agent = self.agents.get(name)
        if agent is None:
            from core.exceptions import AgentNotFound

            raise AgentNotFound(f"Unknown agent: {name}")
        options = dict(options or {})
        context = context or self.create_context(
            target,
            options=options,
            approval_token=approval_token,
            allowed_tools=tuple(agent.allowed_tools) or None,
        )
        if approval_token and context.approval is None:
            context.approval = self._grant_from_options(context.settings, approval_token, options)
        context.approval = context.approval or approval_gate.NO_APPROVAL
        result = agent.run(context, options)
        self.runs.save(context)
        return context, result

    @staticmethod
    def _grant_from_options(settings, token: str, options: Dict[str, Any]):
        actions = set(options.get("approvals") or [])
        if options.get("active") or options.get("rate_limit"):
            actions.add(approval_gate.ACTIVE_TESTING)
        if options.get("run_gdb") or options.get("execute_poc"):
            actions.add(approval_gate.EXPLOIT_EXECUTION)
        return approval_gate.grant(settings, token, actions) if actions else approval_gate.NO_APPROVAL

    def run_module(
        self,
        name: str,
        method: str,
        target: str = "",
        *,
        options: Optional[Dict[str, Any]] = None,
        approval_token: Optional[str] = None,
        pass_target: bool = True,
    ):
        module = self.modules.get(name)
        callable_method = getattr(module, method, None)
        if callable_method is None or method.startswith("_"):
            raise ValueError(f"Module '{name}' has no public method '{method}'")
        options = dict(options or {})
        context = self.create_context(target, options=options, approval_token=approval_token)
        result = (
            callable_method(context, target, options)
            if pass_target
            else callable_method(context, options)
        )
        self.runs.save(context)
        return context, result

    def health(self) -> Dict[str, Any]:
        available = [tool for tool in self.engine.available_tools() if tool["available"]]
        payload = {
            "status": "healthy",
            "platform": "hexstrike-modular",
            "scope_mode": self.settings.scope_mode,
            "approval_required": self.settings.require_approval,
            "tools_total": len(self.tools),
            "tools_available": len(available),
            "modules": self.modules.names(),
            "agents": sorted(self.agents),
            "runs": self.runs.summaries()[:10],
            "cache": self.engine.cache_stats(),
        }
        browser = self.modules.find("browser_automation")
        if browser is not None:
            payload["browser"] = browser.manager.health()
        return payload

    def metadata(self) -> Dict[str, Any]:
        return {
            "tools": self.engine.available_tools(),
            "modules": [module.metadata() for module in self.modules],
            "agents": [agent.metadata() for agent in self.agents.values()],
        }


def build_platform(settings=None, *, tool_registry: Optional[ToolRegistry] = None) -> Platform:
    settings = settings or get_settings()
    settings.ensure_dirs()
    logger = setup_logging(
        settings.log_level,
        json_output=settings.log_json,
        log_file=settings.log_file,
        secrets=settings.secret_values,
    )
    tools = tool_registry or build_tool_registry(settings)
    cache = TTLCache(
        ttl=settings.cache_ttl,
        max_entries=settings.cache_max_entries,
        enabled=settings.cache_enabled,
    )
    engine = ExecutionEngine(
        settings,
        tools,
        process_manager=ProcessManager(
            default_timeout=settings.tool_timeout,
            max_output_bytes=settings.max_output_bytes,
        ),
        cache=cache,
        logger=logger,
    )
    modules = ModuleRegistry()
    recon = modules.register_module(ReconnaissanceModule(engine, logger))
    web = modules.register_module(WebSecurityModule(engine, logger))
    modules.register_module(BinaryAnalysisModule(engine, logger))
    modules.register_module(VulnerabilityResearchModule(engine, logger))
    modules.register_module(BugBountyModule(engine, recon, web, settings, logger))
    modules.register_module(APISecurityModule(engine, logger))
    modules.register_module(ExploitResearchModule(engine, logger))
    browser = modules.register_module(BrowserAutomationModule(engine, settings, logger))

    reporter = ReportGenerator(settings)
    agent_map = build_agents(
        {module.name: module for module in modules},
        settings,
        reporter=reporter,
    )
    lifecycle = Lifecycle(logger)
    lifecycle.on_startup("data_dirs", lambda _container: settings.ensure_dirs())

    def _browser_cleanup(_container=None) -> None:
        """Close every browser session and delete its temporary profile."""
        if browser.config.session.cleanup_on_exit:
            browser.manager.stop_all()

    lifecycle.on_shutdown("browser_cleanup", _browser_cleanup)
    platform = Platform(
        settings=settings,
        tools=tools,
        engine=engine,
        modules=modules,
        agents=agent_map,
        reporter=reporter,
        runs=RunStore(max_entries=200, ttl=6 * 3600),
        lifecycle=lifecycle,
        logger=logger,
    )
    lifecycle.startup(platform)
    return platform
