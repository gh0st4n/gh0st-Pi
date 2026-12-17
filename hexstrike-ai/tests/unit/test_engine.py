from dataclasses import replace

import pytest

from core.approval import ApprovalState
from core.context import AnalysisContext
from core.engine import ExecutionEngine
from core.exceptions import ApprovalRequired, ScopeViolation, ToolNotPermitted, ToolUnavailable
from core.registry import ToolRegistry
from core.scope import ScopeEnforcer
from integrations.base import ParameterSpec, ToolAdapter


class EchoAdapter(ToolAdapter):
    name = "echo"
    binary = "echo"
    target_param = "message"

    @classmethod
    def parameter_specs(cls):
        return (ParameterSpec("message", required=True, max_length=100),)

    def build_command(self, params):
        return ["echo", params["message"]]

    def parse(self, result, params):
        return {"text": result.stdout.strip()}


class RiskyAdapter(EchoAdapter):
    name = "risky"
    risk = "high"
    requires_approval = True


class MissingAdapter(EchoAdapter):
    name = "missing"
    binary = "hexstrike-tool-that-does-not-exist"


def make_engine(settings, *adapters):
    registry = ToolRegistry()
    for adapter in adapters:
        registry.register_tool(adapter)
    return ExecutionEngine(settings, registry, scope=ScopeEnforcer("local"))


def test_engine_runs_allowed_tool(settings):
    engine = make_engine(settings, EchoAdapter())
    result = engine.run_tool("echo", {"message": "127.0.0.1"})
    assert result.success and result.parsed["text"] == "127.0.0.1"


def test_engine_rejects_public_target_in_local_mode(settings):
    engine = make_engine(settings, EchoAdapter())
    with pytest.raises(ScopeViolation):
        engine.run_tool("echo", {"message": "example.com"})


def test_engine_reports_unavailable_tool(settings):
    engine = make_engine(settings, MissingAdapter())
    with pytest.raises(ToolUnavailable):
        engine.run_tool("missing", {"message": "127.0.0.1"})
    assert engine.try_tool("missing", {"message": "127.0.0.1"}) is None


def test_engine_enforces_agent_tool_whitelist(settings):
    engine = make_engine(settings, EchoAdapter())
    context = AnalysisContext(allowed_tools=("nmap",))
    with pytest.raises(ToolNotPermitted):
        engine.run_tool("echo", {"message": "127.0.0.1"}, context)


def test_engine_requires_approval_for_risky_tool(settings):
    protected = replace(settings, require_approval=True, approval_token="s3cret")
    engine = make_engine(protected, RiskyAdapter())
    with pytest.raises(ApprovalRequired):
        engine.run_tool("risky", {"message": "127.0.0.1"})
    context = AnalysisContext(approval=ApprovalState(frozenset({"destructive_tool"})))
    result = engine.run_tool("risky", {"message": "127.0.0.1"}, context)
    assert result.success


def test_engine_caches_successful_results(settings):
    cached_settings = replace(settings, cache_enabled=True)
    engine = make_engine(cached_settings, EchoAdapter())
    first = engine.run_tool("echo", {"message": "127.0.0.1"})
    second = engine.run_tool("echo", {"message": "127.0.0.1"})
    assert first.cached is False
    assert second.cached is True
    assert engine.cache_stats()["hits"] == 1
