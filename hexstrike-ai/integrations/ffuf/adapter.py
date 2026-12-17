"""ffuf integration: active HTTP path discovery with a fixed argv."""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Tuple

from integrations.base import ParameterSpec, ToolAdapter
from services.process_manager import ProcessResult
from services.result_processor import parse_ffuf_silent


class FfufAdapter(ToolAdapter):
    name = "ffuf"
    category = "web_discovery"
    domain = "web_security"
    binary = "ffuf"
    description = "HTTP path and content discovery through ffuf."
    risk = "medium"
    timeout = 600
    parser = "ffuf"
    cacheable = False
    requires_approval = True
    approval_action = "active_testing"
    target_param = "target"

    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return (
            ParameterSpec(
                "target", "string", required=True,
                pattern=r"^https?://[^\s]{1,400}$",
                description="Target URL; FUZZ is appended when missing",
            ),
            ParameterSpec("wordlist", "path", required=True,
                          description="Wordlist file path"),
            ParameterSpec("extensions", "string", default="",
                          pattern=r"^[A-Za-z0-9,]{0,100}$",
                          description="Comma separated extensions such as php,html"),
            ParameterSpec("match_codes", "string", default="200,204,301,302,307,401,403",
                          pattern=r"^[0-9,]{0,100}$",
                          description="HTTP status codes shown in ffuf results"),
        )

    def build_command(self, params: Mapping[str, Any]) -> List[str]:
        target = params["target"]
        if "FUZZ" not in target:
            target = target.rstrip("/") + "/FUZZ"
        argv = [
            "ffuf", "-s", "-noninteractive",
            "-u", target,
            "-w", params["wordlist"],
            "-mc", params.get("match_codes") or "200,204,301,302,307,401,403",
        ]
        if params.get("extensions"):
            argv += ["-e", params["extensions"]]
        return argv

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        matches = parse_ffuf_silent(result.stdout)
        return {
            "target": params.get("target"),
            "matches": matches,
            "match_count": len(matches),
        }
