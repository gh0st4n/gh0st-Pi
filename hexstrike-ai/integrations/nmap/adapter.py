"""Nmap integration: controlled argv construction and port parsing."""

from __future__ import annotations

import re
import shlex
from typing import Any, Dict, List, Mapping, Tuple

from core.exceptions import ValidationError
from integrations.base import ParameterSpec, ToolAdapter
from services.process_manager import ProcessResult
from services.result_processor import parse_nmap_ports

_TOKEN_RE = re.compile(r"^-{1,2}[A-Za-z0-9][A-Za-z0-9_-]*(=[A-Za-z0-9._:,/+-]+)?$")
_ALLOWED_SCAN_TYPES = (
    "-sV", "-sCV", "-sS", "-sT", "-sU", "-sn", "-A", "-O", "-sV -sC", "-Pn", "-T4",
)


class NmapAdapter(ToolAdapter):
    name = "nmap"
    category = "reconnaissance"
    domain = "reconnaissance"
    binary = "nmap"
    description = "Port, service and version discovery."
    risk = "medium"
    timeout = 600
    parser = "nmap"
    target_param = "target"

    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return (
            ParameterSpec("target", "string", required=True,
                          pattern=r"^[A-Za-z0-9._:\[\]/-]{1,253}$",
                          description="Host, IP or CIDR to scan"),
            ParameterSpec("scan_type", "string", default="-sV", choices=_ALLOWED_SCAN_TYPES,
                          description="Fixed scan type preset"),
            ParameterSpec("ports", "string", default="", pattern=r"^[0-9,\-]{0,200}$",
                          description="Port list such as 22,80,443 or 1-1000"),
            ParameterSpec("additional_args", "string", default="", max_length=300,
                          pattern=r"^[A-Za-z0-9 _./:,=+@%\[\]\-]*$",
                          description="Extra nmap flags"),
        )

    @staticmethod
    def _split_args(value: str) -> List[str]:
        tokens = shlex.split(value or "")
        for token in tokens:
            if not _TOKEN_RE.match(token):
                raise ValidationError(f"Invalid nmap argument: {token!r}")
        return tokens

    def build_command(self, params: Mapping[str, Any]) -> List[str]:
        argv = ["nmap", *self._split_args(params["scan_type"])]
        if params.get("ports"):
            argv += ["-p", params["ports"]]
        argv += self._split_args(params.get("additional_args", ""))
        argv += ["--", params["target"]]
        return argv

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        ports = parse_nmap_ports(result.stdout)
        return {
            "target": params.get("target"),
            "open_ports": ports,
            "open_count": len(ports),
            "raw_line_count": len(result.stdout.splitlines()),
        }
