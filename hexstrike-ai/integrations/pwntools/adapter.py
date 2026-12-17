"""pwntools integration: read only ELF metadata through a fixed script."""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, Mapping, Tuple

from core.exceptions import ParseError
from integrations.base import ParameterSpec, ToolAdapter
from services.process_manager import ProcessResult

_SCRIPT = r"""
import json, sys
from pwnlib.elf import ELF
path = sys.argv[1]
elf = ELF(path, checksec=False)
data = {
    "path": path,
    "arch": elf.arch,
    "bits": elf.bits,
    "endian": elf.endian,
    "os": elf.os,
    "pie": bool(elf.pie),
    "nx": bool(elf.nx),
    "canary": bool(elf.canary),
    "relro": str(elf.relro),
    "entry": hex(elf.entry),
    "symbols": len(elf.symbols),
    "got_entries": len(elf.got),
    "plt_entries": len(elf.plt),
}
print(json.dumps(data))
"""


class PwntoolsAdapter(ToolAdapter):
    name = "pwntools"
    category = "reverse_engineering"
    domain = "reverse_engineering"
    binary = ""
    library = "pwn"
    description = "Binary metadata and protections through the pwntools ELF parser."
    risk = "low"
    timeout = 180
    parser = "pwntools"

    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return (ParameterSpec("binary", "path", required=True, description="Local ELF file"),)

    def build_command(self, params: Mapping[str, Any]) -> list:
        return [sys.executable, "-c", _SCRIPT, params["binary"]]

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        for line in reversed(result.stdout.splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(data, dict):
                    return data
        raise ParseError("pwntools did not return JSON metadata", details={"stderr": result.stderr[-400:]})
