"""Agent registry with metadata overrides from config/agents.yaml."""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional, Type

from agents.api_security_agent import APISecurityAgent
from agents.base import BaseAgent
from agents.browser_agent import BrowserAgent
from agents.bug_bounty_agent import BugBountyAgent
from agents.exploit_research_agent import ExploitResearchAgent
from agents.recon_agent import ReconAgent
from agents.report_agent import ReportAgent
from agents.reverse_engineering_agent import ReverseEngineeringAgent
from agents.vulnerability_agent import VulnerabilityResearchAgent
from agents.web_security_agent import WebSecurityAgent
from config import load_yaml

AGENT_CLASSES: Dict[str, Type[BaseAgent]] = {
    cls.name: cls
    for cls in (
        ReconAgent,
        ReverseEngineeringAgent,
        VulnerabilityResearchAgent,
        BugBountyAgent,
        WebSecurityAgent,
        APISecurityAgent,
        BrowserAgent,
        ExploitResearchAgent,
        ReportAgent,
    )
}

logger = logging.getLogger("hexstrike.agents")


def build_agents(
    modules: Dict[str, Any],
    settings,
    *,
    reporter=None,
    config: Optional[dict] = None,
) -> Dict[str, BaseAgent]:
    document = config if config is not None else load_yaml(settings.agents_config)
    entries = (document or {}).get("agents", {}) or {}
    agents: Dict[str, BaseAgent] = {}
    for name, agent_cls in AGENT_CLASSES.items():
        entry = entries.get(name, {}) if isinstance(entries, dict) else {}
        instance = agent_cls(modules, settings, reporter=reporter)
        if isinstance(entry, dict):
            if entry.get("enabled") is False:
                logger.info("agent_disabled", extra={"event": "agent_disabled", "agent": name})
                continue
            if entry.get("description"):
                instance.description = str(entry["description"])
            if isinstance(entry.get("tools"), list):
                instance.allowed_tools = tuple(str(tool) for tool in entry["tools"])
        agents[name] = instance
    for name in entries.keys() if isinstance(entries, dict) else []:
        if name not in AGENT_CLASSES:
            logger.warning("agent_unknown", extra={"event": "agent_unknown", "agent": name})
    return agents
