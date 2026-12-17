"""angr integration: fast CFG recovery with optional symbolic exploration."""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, Mapping, Tuple

from core.exceptions import ParseError
from integrations.base import ParameterSpec, ToolAdapter
from services.process_manager import ProcessResult

_SCRIPT = r"""
import json, sys
import angr

path = sys.argv[1]
target = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] else None
project = angr.Project(path, auto_load_libs=False)
cfg = project.analyses.CFGFast()
functions = list(cfg.kernel.functions)
result = {
    "path": path,
    "arch": project.arch.name,
    "bits": project.arch.bits,
    "entry": hex(project.entry),
    "functions": len(functions),
    "call_edges": sum(len(f.transition_graph.edges) for f in functions[:500]),
    "symbolic_execution": False
}
if target:
    try:
        state = project.factory.entry_state()
        simgr = project.factory.simgr(state)
        simgr.explore(find=int(target, 16), num_find=1)
        result["symbolic_execution"] = True
        result["paths_found"] = len(simgr.found)
        result["deadended"] = len(simgr.deadended)
        result["errored"] = len(simgr.errored)
    except Exception as exc:
        result["symbolic_error"] = str(exc)[:300]
print(json.dumps(result))
"""


class AngrAdapter(ToolAdapter):
    name = "angr"
    category = "reverse_engineering"
    domain = "reverse_engineering"
    binary = ""
    library = "angr"
    description = "Symbolic execution library presence and CFG recovery."
    risk = "medium"
    timeout = 600
    parser = "angr"

    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return (
            ParameterSpec("binary", "path", required=True, description="Local binary to analyze"),
            ParameterSpec("find_address", "string", default="", pattern=r"^(0x[0-9a-fA-F]{1,16})?$",
                          description="Optional address to reach with symbolic execution"),
        )

    def build_command(self, params: Mapping[str, Any]) -> list:
        return [sys.executable, "-c", _SCRIPT, params["binary"], params.get("find_address", "")]

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        for line in reversed(result.stdout.splitlines()):
            if line.strip().startswith("{"):
                try:
                    return json.loads(line.strip())
                except json.JSONDecodeError:
                    continue
        raise ParseError("angr did not return JSON output", details={"stderr": result.stderr[-400:]})
