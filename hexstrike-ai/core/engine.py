"""Tool execution pipeline: validate, scope check, approve, execute, normalize."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from core import approval as approval_gate
from core.approval import ApprovalState
from core.context import AnalysisContext, ToolRecord
from core.exceptions import (
    HexStrikeError,
    ParseError,
    ScopeViolation,
    ToolExecutionError,
    ToolNotFound,
    ToolNotPermitted,
    ToolUnavailable,
)
from core.registry import ToolRegistry
from core.scope import ScopeEnforcer
from services.cache import TTLCache
from services.process_manager import ProcessManager, ProcessResult


@dataclass
class ToolResult:
    tool: str
    success: bool
    available: bool = True
    argv: List[str] = field(default_factory=list)
    exit_code: Optional[int] = None
    duration: float = 0.0
    stdout: str = ""
    stderr: str = ""
    parsed: Dict[str, Any] = field(default_factory=dict)
    cached: bool = False
    timed_out: bool = False
    truncated: bool = False
    error: Optional[str] = None
    params: Dict[str, Any] = field(default_factory=dict)
    approval_required: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tool": self.tool,
            "success": self.success,
            "available": self.available,
            "argv": self.argv,
            "exit_code": self.exit_code,
            "duration": round(self.duration, 3),
            "stdout": self.stdout,
            "stderr": self.stderr,
            "parsed": self.parsed,
            "cached": self.cached,
            "timed_out": self.timed_out,
            "truncated": self.truncated,
            "error": self.error,
            "params": self.params,
            "approval_required": self.approval_required,
        }


class ExecutionEngine:
    """Single entry point for all external tool runs."""

    def __init__(
        self,
        settings,
        registry: ToolRegistry,
        *,
        process_manager: Optional[ProcessManager] = None,
        cache: Optional[TTLCache] = None,
        scope: Optional[ScopeEnforcer] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.process_manager = process_manager or ProcessManager(
            default_timeout=settings.tool_timeout,
            max_output_bytes=settings.max_output_bytes,
        )
        self.cache = cache or TTLCache(
            ttl=settings.cache_ttl,
            max_entries=settings.cache_max_entries,
            enabled=settings.cache_enabled,
        )
        self.scope = scope or ScopeEnforcer.from_settings(settings)
        self.logger = logger or logging.getLogger("hexstrike.engine")

    def _check_scope(self, adapter, params: Dict[str, Any]) -> None:
        target_param = getattr(adapter, "target_param", None)
        if target_param and params.get(target_param):
            try:
                self.scope.validate(str(params[target_param]))
            except ScopeViolation:
                raise
            except HexStrikeError:
                raise

    def run_tool(
        self,
        name: str,
        params: Optional[Dict[str, Any]] = None,
        context: Optional[AnalysisContext] = None,
    ) -> ToolResult:
        params = dict(params or {})
        adapter = self.registry.find(name)
        if adapter is None:
            raise ToolNotFound(f"Unknown tool: {name}")
        if context is not None and not context.tool_allowed(name):
            raise ToolNotPermitted(
                f"Tool '{name}' is not allowed for this agent",
                details={"allowed": sorted(context.allowed_tools or [])},
            )
        if not adapter.available():
            detail = adapter.availability_detail()
            raise ToolUnavailable(
                f"Tool '{name}' is not installed or is disabled",
                details={"missing": detail["missing"], "hint": detail["hint"]},
            )

        cleaned = adapter.validate_params(params)
        self._check_scope(adapter, cleaned)

        if getattr(adapter, "requires_approval", False):
            state: Optional[ApprovalState] = context.approval if context else None
            try:
                approval_gate.require(
                    self.settings, state, getattr(adapter, "approval_action", approval_gate.DESTRUCTIVE_TOOL)
                )
            except approval_gate.ApprovalRequired as exc:
                raise approval_gate.ApprovalRequired(
                    exc.message, details={**exc.details, "tool": name}
                ) from exc

        cache_key = TTLCache.make_key(name, cleaned)
        if adapter.cacheable:
            cached = self.cache.get(cache_key)
            if cached:
                result = ToolResult(
                    tool=name,
                    success=True,
                    available=True,
                    argv=cached.get("argv", []),
                    exit_code=0,
                    duration=0.0,
                    stdout=cached.get("stdout", ""),
                    stderr=cached.get("stderr", ""),
                    parsed=cached.get("parsed", {}),
                    cached=True,
                    params=cleaned,
                )
                if context is not None:
                    context.record_tool(ToolRecord(tool=name, success=True, duration=0.0, cached=True))
                return result

        argv = adapter.build_command(cleaned)
        started = time.monotonic()
        try:
            process: ProcessResult = self.process_manager.run(
                argv, timeout=getattr(adapter, "timeout", None)
            )
        except HexStrikeError as exc:
            if context is not None:
                context.record_tool(
                    ToolRecord(tool=name, success=False, duration=time.monotonic() - started, error=exc.message)
                )
            raise

        parsed: Dict[str, Any] = {}
        parse_error: Optional[str] = None
        try:
            parsed = adapter.parse(process, cleaned) or {}
        except ParseError as exc:
            parse_error = exc.message
        except Exception as exc:  # a parser bug must not lose the raw output
            parse_error = f"{type(exc).__name__}: {exc}"

        success = process.exit_code == 0 and not process.timed_out and process.error is None
        result = ToolResult(
            tool=name,
            success=success,
            available=True,
            argv=argv,
            exit_code=process.exit_code,
            duration=process.duration,
            stdout=process.stdout,
            stderr=process.stderr,
            parsed=parsed,
            timed_out=process.timed_out,
            truncated=process.truncated,
            error=parse_error or process.error,
            params=cleaned,
            approval_required=bool(getattr(adapter, "requires_approval", False)),
        )
        if success and adapter.cacheable:
            self.cache.set(
                cache_key,
                {"argv": argv, "stdout": process.stdout, "stderr": process.stderr, "parsed": parsed},
            )
        if context is not None:
            context.record_tool(
                ToolRecord(
                    tool=name,
                    success=success,
                    duration=process.duration,
                    cached=False,
                    error=result.error,
                )
            )
        self.logger.info(
            "tool_finished",
            extra={
                "event": "tool_finished",
                "tool": name,
                "success": success,
                "duration": round(process.duration, 3),
                "exit_code": process.exit_code,
            },
        )
        return result

    def try_tool(
        self,
        name: str,
        params: Optional[Dict[str, Any]] = None,
        context: Optional[AnalysisContext] = None,
    ) -> Optional[ToolResult]:
        """Run a tool and return None when it is unavailable or not allowed."""
        try:
            return self.run_tool(name, params, context)
        except (ToolUnavailable, ToolNotPermitted, ToolNotFound) as exc:
            if context is not None:
                context.note(f"Skipped tool '{name}': {exc.message}")
            self.logger.info(
                "tool_skipped",
                extra={"event": "tool_skipped", "tool": name, "reason": exc.message},
            )
            return None
        except ToolExecutionError as exc:
            if context is not None:
                context.note(f"Tool '{name}' failed to run: {exc.message}")
            return None

    def available_tools(self) -> List[Dict[str, Any]]:
        return [adapter.availability_detail() for adapter in self.registry]

    def cache_stats(self) -> Dict[str, Any]:
        return self.cache.stats()
