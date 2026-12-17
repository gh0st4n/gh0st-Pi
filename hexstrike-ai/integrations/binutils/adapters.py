"""Small adapters for binutils style tools: strings, objdump, binwalk, checksec."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Mapping, Tuple

from integrations.base import ParameterSpec, ToolAdapter
from services.process_manager import ProcessResult

_SECTION_LINE = re.compile(
    r"^\s*\d+\s+(\S+)\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)"
)
_BINWALK_LINE = re.compile(r"^(\d+)\s+(0x[0-9A-Fa-f]+)\s+(.+)$")


class StringsAdapter(ToolAdapter):
    name = "strings"
    category = "reverse_engineering"
    domain = "reverse_engineering"
    binary = "strings"
    description = "Printable string extraction with a minimum length filter."
    risk = "low"
    timeout = 180
    parser = "strings"

    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return (
            ParameterSpec("binary", "path", required=True),
            ParameterSpec("min_length", "int", default=6, minimum=4, maximum=64),
        )

    def build_command(self, params: Mapping[str, Any]) -> List[str]:
        return ["strings", f"-n{params['min_length']}", "--", params["binary"]]

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        interesting = [
            line for line in lines
            if any(token in line.lower() for token in ("http", "password", "token", "secret", "/bin/", "flag", "/etc/"))
        ]
        return {
            "binary": params.get("binary"),
            "count": len(lines),
            "strings": lines[:1000],
            "interesting": interesting[:100],
        }


class ObjdumpAdapter(ToolAdapter):
    name = "objdump"
    category = "reverse_engineering"
    domain = "reverse_engineering"
    binary = "objdump"
    description = "ELF section headers and symbols."
    risk = "low"
    timeout = 300
    parser = "objdump"

    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return (ParameterSpec("binary", "path", required=True),)

    def build_command(self, params: Mapping[str, Any]) -> List[str]:
        return ["objdump", "-h", "--", params["binary"]]

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        sections: List[Dict[str, Any]] = []
        for line in result.stdout.splitlines():
            match = _SECTION_LINE.match(line)
            if match:
                sections.append(
                    {
                        "name": match.group(1),
                        "size": int(match.group(2), 16),
                        "vma": match.group(3),
                        "file_offset": match.group(4),
                    }
                )
        return {"binary": params.get("binary"), "sections": sections, "section_count": len(sections)}


class BinwalkAdapter(ToolAdapter):
    name = "binwalk"
    category = "reverse_engineering"
    domain = "reverse_engineering"
    binary = "binwalk"
    description = "Firmware and embedded file signature scanning."
    risk = "low"
    timeout = 300
    parser = "binwalk"

    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return (ParameterSpec("binary", "path", required=True),)

    def build_command(self, params: Mapping[str, Any]) -> List[str]:
        return ["binwalk", params["binary"]]

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        entries: List[Dict[str, Any]] = []
        for line in result.stdout.splitlines():
            match = _BINWALK_LINE.match(line.strip())
            if match:
                entries.append(
                    {"offset": match.group(2), "description": match.group(3).strip()}
                )
        return {"binary": params.get("binary"), "signatures": entries, "signature_count": len(entries)}


class ChecksecAdapter(ToolAdapter):
    name = "checksec"
    category = "reverse_engineering"
    domain = "reverse_engineering"
    binary = "checksec"
    description = "Binary mitigation report (NX, PIE, RELRO, canary)."
    risk = "low"
    timeout = 120
    parser = "checksec"

    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return (ParameterSpec("binary", "path", required=True),)

    def build_command(self, params: Mapping[str, Any]) -> List[str]:
        return ["checksec", "--file", params["binary"], "--output=json"]

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        text = result.stdout.strip()
        if text.startswith("{"):
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                payload = {}
            if isinstance(payload, dict):
                return {"binary": params.get("binary"), "protections": payload}
        protections: Dict[str, Any] = {}
        for line in result.stdout.splitlines():
            if ":" in line:
                key, _, value = line.partition(":")
                protections[key.strip()] = value.strip()
        return {"binary": params.get("binary"), "protections": protections, "raw": text[:2000]}
