"""subfinder integration: passive subdomain discovery."""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Tuple

from integrations.base import ParameterSpec, ToolAdapter
from services.process_manager import ProcessResult
from services.result_processor import parse_subfinder_jsonl


class SubfinderAdapter(ToolAdapter):
    name = "subfinder"
    category = "reconnaissance"
    domain = "reconnaissance"
    binary = "subfinder"
    description = "Passive subdomain discovery through subfinder."
    risk = "low"
    timeout = 300
    parser = "subfinder"
    cacheable = True
    target_param = "domain"

    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return (
            ParameterSpec(
                "domain", "string", required=True,
                pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$",
                description="Domain name to enumerate",
            ),
            ParameterSpec("sources", "string", default="",
                          pattern=r"^[A-Za-z0-9,_-]{0,200}$",
                          description="Comma separated passive sources"),
        )

    def build_command(self, params: Mapping[str, Any]) -> List[str]:
        argv = ["subfinder", "-d", params["domain"], "-silent", "-json"]
        if params.get("sources"):
            argv += ["-sources", params["sources"]]
        return argv

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        hosts = parse_subfinder_jsonl(result.stdout)
        return {
            "domain": params.get("domain"),
            "hosts": hosts,
            "subdomains": [item["host"] for item in hosts],
            "count": len(hosts),
        }
