"""Nuclei integration: JSONL findings with templated scans."""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Tuple

from integrations.base import ParameterSpec, ToolAdapter
from services.process_manager import ProcessResult
from services.result_processor import parse_nuclei_jsonl


class NucleiAdapter(ToolAdapter):
    name = "nuclei"
    category = "vulnerability_scanning"
    domain = "vulnerability_research"
    binary = "nuclei"
    description = "Template driven vulnerability scanner with JSONL output."
    risk = "high"
    timeout = 900
    parser = "nuclei"
    cacheable = False
    requires_approval = True
    approval_action = "active_testing"
    target_param = "target"

    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return (
            ParameterSpec("target", "string", required=True,
                          pattern=r"^[A-Za-z0-9._:\[\]/-]{1,253}$",
                          description="URL or host to scan"),
            ParameterSpec("severity", "string", default="",
                          choices=("", "critical", "high", "medium", "low", "info")),
            ParameterSpec("tags", "string", default="", max_length=200,
                          pattern=r"^[A-Za-z0-9,._-]*$"),
            ParameterSpec("templates", "string", default="", max_length=300,
                          pattern=r"^[A-Za-z0-9._/-]*$",
                          description="Single template or template directory path"),
        )

    def build_command(self, params: Mapping[str, Any]) -> List[str]:
        target = params["target"]
        if "://" not in target:
            target = f"https://{target}"
        argv = ["nuclei", "-u", target, "-jsonl", "-silent", "-no-color", "-duc"]
        if params.get("severity"):
            argv += ["-severity", params["severity"]]
        if params.get("tags"):
            argv += ["-tags", params["tags"]]
        if params.get("templates"):
            argv += ["-t", params["templates"]]
        return argv

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        records: List[Dict[str, Any]] = parse_nuclei_jsonl(result.stdout)
        return {
            "target": params.get("target"),
            "matches": records,
            "match_count": len(records),
        }
