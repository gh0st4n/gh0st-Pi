"""GDB integration in batch mode with a fixed command set."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Tuple

from integrations.base import ParameterSpec, ToolAdapter
from services.process_manager import ProcessResult

_FUNCTION_LINE = re.compile(r"^(0x[0-9a-fA-F]+)\s+(\S.*)$")
_COMMANDS = ("info functions", "info files", "info sharedlibrary", "info address main")


class GdbAdapter(ToolAdapter):
    name = "gdb"
    category = "reverse_engineering"
    domain = "reverse_engineering"
    binary = "gdb"
    description = "Batch mode inspection of a local binary. Runs the target process."
    risk = "high"
    timeout = 300
    parser = "gdb"
    cacheable = False
    requires_approval = True
    approval_action = "exploit_execution"

    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return (
            ParameterSpec("binary", "path", required=True, description="Local binary to inspect"),
            ParameterSpec("commands", "string", default="info functions", choices=_COMMANDS,
                          description="Fixed read-only gdb command"),
        )

    def build_command(self, params: Mapping[str, Any]) -> List[str]:
        return [
            "gdb", "-batch", "-nx", "-q",
            "-ex", "set pagination off",
            "-ex", "set confirm off",
            "-ex", params["commands"],
            params["binary"],
        ]

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        symbols: List[Dict[str, Any]] = []
        for line in result.stdout.splitlines():
            match = _FUNCTION_LINE.match(line.strip())
            if match:
                symbols.append({"address": match.group(1), "name": match.group(2).strip()[:200]})
        return {
            "binary": params.get("binary"),
            "command": params.get("commands"),
            "symbols": symbols[:500],
            "symbol_count": len(symbols),
            "contains_main": "main" in result.stdout,
        }
