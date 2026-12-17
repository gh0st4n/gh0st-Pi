"""Base contract for domain modules."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from core.context import AnalysisContext, Finding
from core.exceptions import ScopeViolation
from core.engine import ExecutionEngine, ToolResult


@dataclass
class ModuleResult:
    module: str
    success: bool = True
    data: Dict[str, Any] = field(default_factory=dict)
    findings: List[Finding] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    skipped_tools: List[str] = field(default_factory=list)
    duration: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "module": self.module,
            "success": self.success,
            "duration": round(self.duration, 3),
            "data": self.data,
            "findings": [f.to_dict() for f in self.findings],
            "errors": self.errors,
            "skipped_tools": self.skipped_tools,
        }


class SecurityModule:
    """Business logic for one security domain. No HTTP or MCP code here."""

    name: str = ""
    description: str = ""
    requires_tools: tuple = ()

    def __init__(self, engine: ExecutionEngine, logger: Optional[logging.Logger] = None) -> None:
        self.engine = engine
        self.logger = logger or logging.getLogger(f"hexstrike.modules.{self.name or 'base'}")

    # -- shared helpers ---------------------------------------------------
    def enforce_scope(self, context: AnalysisContext, target: str) -> str:
        if context.scope is not None:
            allowed, reason = context.scope.check(target)
            if not allowed:
                raise ScopeViolation(reason, details={"target": target})
            return target
        return self.engine.scope.validate(target)

    def run_tool(
        self,
        context: AnalysisContext,
        name: str,
        params: Dict[str, Any],
        result: ModuleResult,
    ) -> Optional[ToolResult]:
        tool_result = self.engine.try_tool(name, params, context)
        if tool_result is None:
            result.skipped_tools.append(name)
        return tool_result

    def record(self, context: AnalysisContext, result: ModuleResult) -> ModuleResult:
        context.record_module(self.name or result.module, result.to_dict())
        context.add_findings(result.findings)
        return result

    def metadata(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "requires_tools": list(self.requires_tools),
            "available_tools": {
                name: self.engine.registry.find(name).available()
                for name in self.requires_tools
                if self.engine.registry.find(name) is not None
            },
        }


class Timer:
    """Monotonic timer that reports elapsed time inside and after the block."""

    def __init__(self) -> None:
        self.started: float = 0.0
        self._elapsed: Optional[float] = 0.0

    def __enter__(self) -> "Timer":
        self.started = time.monotonic()
        self._elapsed = None
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self._elapsed = time.monotonic() - self.started

    @property
    def elapsed(self) -> float:
        if self._elapsed is not None:
            return self._elapsed
        return time.monotonic() - self.started
