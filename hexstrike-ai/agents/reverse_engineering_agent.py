"""ReverseEngineeringAgent: static binary analysis and protection review."""

from __future__ import annotations

from typing import Any, Dict

from agents.base import BaseAgent
from core.context import AnalysisContext
from core.exceptions import ValidationError


class ReverseEngineeringAgent(BaseAgent):
    name = "reverse_engineering"
    domain = "reverse_engineering"
    description = "Binary metadata, strings, disassembly and protection analysis."
    module_names = ("reverse_engineering",)
    allowed_tools = ("strings", "objdump", "radare2", "ghidra", "gdb", "pwntools", "angr",
                     "binwalk", "checksec")

    def execute(self, context: AnalysisContext, options: Dict[str, Any]) -> Dict[str, Any]:
        binary = options.get("binary") or context.target
        if not binary:
            raise ValidationError("A local binary path is required for reverse engineering")
        module = self.modules[self.module_names[0]]
        result = module.analyze(context, binary, options)
        next_actions = []
        protections = result.data.get("binary", {}).get("protections", {})
        if protections.get("executable_stack"):
            next_actions.append("Rebuild with a non executable stack before exploit research.")
        if result.skipped_tools:
            next_actions.append(
                f"Install the missing tools for full coverage: {', '.join(sorted(set(result.skipped_tools)))}"
            )
        if not result.findings:
            next_actions.append("No protection gaps were found; continue with manual code review.")
        return {
            "module_result": result.to_dict(),
            "errors": list(result.errors),
            "next_actions": next_actions,
        }
