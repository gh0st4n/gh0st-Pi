"""Reconnaissance: passive fingerprinting and separate active scanning."""

from __future__ import annotations

import re
import socket
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import requests

from core.context import AnalysisContext, Evidence, Finding, Severity
from modules.base import ModuleResult, SecurityModule, Timer

_VERSION_RE = re.compile(r"\d+\.\d+")
_TECH_HEADERS = {
    "server": "web server",
    "x-powered-by": "application framework",
    "x-aspnet-version": "ASP.NET",
    "x-generator": "site generator",
    "via": "proxy",
}


def normalize_url(target: str, default_scheme: str = "https") -> str:
    value = target.strip()
    if "://" not in value:
        return f"{default_scheme}://{value}"
    return value


class ReconnaissanceModule(SecurityModule):
    """Discovery only. Passive and active phases never mix in one call."""

    name = "reconnaissance"
    description = "DNS resolution, HTTP fingerprinting and port discovery."
    requires_tools = ("nmap",)

    def passive(
        self,
        context: AnalysisContext,
        target: str,
        options: Optional[Dict[str, Any]] = None,
    ) -> ModuleResult:
        options = options or {}
        timer = Timer()
        with timer:
            result = ModuleResult(module=self.name)
            self.enforce_scope(context, target)
            url = normalize_url(target, options.get("scheme", "https"))
            host = urlparse(url).hostname or target
            data: Dict[str, Any] = {"target": target, "url": url, "host": host}

            try:
                addresses = sorted({info[4][0] for info in socket.getaddrinfo(host, None)})
                data["dns"] = {"resolved": True, "addresses": addresses[:10]}
                data["resolved_ips"] = addresses[:10]
            except socket.gaierror as exc:
                data["dns"] = {"resolved": False, "error": str(exc)}
                result.errors.append(f"DNS resolution failed for {host}: {exc}")

            timeout = min(30, int(options.get("timeout", 15)))
            try:
                response = requests.get(
                    url,
                    timeout=timeout,
                    allow_redirects=True,
                    headers={"User-Agent": "HexStrike-AI/7.0 (authorized assessment)"},
                )
                headers = {k.lower(): v for k, v in response.headers.items()}
                body = response.text[:200_000]
                title_match = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
                technologies = [
                    label for header, label in _TECH_HEADERS.items() if header in headers
                ]
                data["http"] = {
                    "status_code": response.status_code,
                    "final_url": response.url,
                    "server": headers.get("server"),
                    "powered_by": headers.get("x-powered-by"),
                    "title": (title_match.group(1).strip()[:200] if title_match else None),
                    "technologies": technologies,
                    "redirect_chain": [r.status_code for r in response.history],
                }
                if headers.get("server") and _VERSION_RE.search(headers["server"]):
                    result.findings.append(
                        Finding(
                            title="Server version disclosure",
                            severity=Severity.LOW,
                            module=self.name,
                            target=url,
                            description=(
                                "The HTTP response advertises a server version. "
                                "Version banners help attackers pick exploits."
                            ),
                            confidence=0.9,
                            evidence=[
                                Evidence(
                                    kind="http_header",
                                    description="Server response header",
                                    data={"header": "Server", "value": headers["server"]},
                                    source="http-probe",
                                )
                            ],
                            cwe=("CWE-200",),
                            remediation="Remove or generalize the Server header.",
                            metadata={"location": url},
                        )
                    )
            except requests.RequestException as exc:
                data["http"] = {"error": str(exc)}
                result.errors.append(f"HTTP fingerprint failed: {exc}")

            robots = f"{url.rstrip('/')}/robots.txt"
            try:
                robots_response = requests.get(robots, timeout=timeout, allow_redirects=False,
                                               headers={"User-Agent": "HexStrike-AI/7.0"})
                data["robots_txt"] = {
                    "status_code": robots_response.status_code,
                    "disallow": [
                        line.split(":", 1)[1].strip()
                        for line in robots_response.text.splitlines()[:200]
                        if line.lower().startswith("disallow:")
                    ][:50],
                }
            except requests.RequestException as exc:
                data["robots_txt"] = {"error": str(exc)}

            result.data = data
        result.duration = timer.elapsed
        return self.record(context, result)

    def active(
        self,
        context: AnalysisContext,
        target: str,
        options: Optional[Dict[str, Any]] = None,
    ) -> ModuleResult:
        options = options or {}
        timer = Timer()
        with timer:
            result = ModuleResult(module=self.name)
            self.enforce_scope(context, target)
            host = urlparse(target).hostname or target
            tool_result = self.run_tool(
                context,
                "nmap",
                {
                    "target": host,
                    "scan_type": options.get("scan_type", "-sV"),
                    "ports": options.get("ports", "1-1000"),
                    "additional_args": options.get("additional_args", "-T4 -Pn"),
                },
                result,
            )
            if tool_result is None:
                result.success = False
                result.errors.append("nmap is not available; active discovery skipped")
                result.data = {"target": host, "open_ports": [], "skipped": True}
                result.duration = timer.elapsed
                return self.record(context, result)

            ports: List[Dict[str, Any]] = tool_result.parsed.get("open_ports", [])
            result.data = {
                "target": host,
                "open_ports": ports,
                "open_count": len(ports),
                "success": tool_result.success,
            }
            if ports:
                result.findings.append(
                    Finding(
                        title=f"{len(ports)} exposed network services",
                        severity=Severity.INFO,
                        module=self.name,
                        target=target,
                        description="Open ports observed by nmap. Confirm each service is intended.",
                        confidence=0.8,
                        evidence=[
                            Evidence(
                                kind="scan_result",
                                description="nmap open port list",
                                data={"ports": ports},
                                source="nmap",
                            )
                        ],
                        metadata={"location": host},
                    )
                )
            if tool_result.error:
                result.errors.append(tool_result.error)
        result.duration = timer.elapsed
        return self.record(context, result)

    def subdomains(
        self,
        context: AnalysisContext,
        target: str,
        options: Optional[Dict[str, Any]] = None,
    ) -> ModuleResult:
        """Passive subdomain discovery through the shared subfinder adapter."""
        options = options or {}
        timer = Timer()
        with timer:
            result = ModuleResult(module=self.name)
            self.enforce_scope(context, target)
            host = urlparse(target).hostname or target
            tool_result = self.run_tool(
                context,
                "subfinder",
                {"domain": host, "sources": options.get("sources", "")},
                result,
            )
            if tool_result is None:
                result.success = False
                result.errors.append("subfinder is not available; subdomain discovery skipped")
                result.data = {"target": host, "subdomains": [], "skipped": True}
                result.duration = timer.elapsed
                return self.record(context, result)
            hosts = tool_result.parsed.get("hosts", [])
            subdomains = tool_result.parsed.get("subdomains", [])
            result.data = {
                "target": host,
                "subdomains": subdomains,
                "hosts": hosts,
                "count": len(subdomains),
                "success": tool_result.success,
            }
            if subdomains:
                result.findings.append(
                    Finding(
                        title=f"{len(subdomains)} subdomains discovered",
                        severity=Severity.INFO,
                        module=self.name,
                        target=target,
                        description=(
                            "Passive subdomain discovery results. Confirm each asset belongs "
                            "to the authorized program scope."
                        ),
                        confidence=0.7,
                        evidence=[
                            Evidence(
                                kind="tool_output",
                                description="subfinder host list",
                                data={"hosts": hosts[:50]},
                                source="subfinder",
                            )
                        ],
                        metadata={"location": host},
                    )
                )
            if tool_result.error:
                result.errors.append(tool_result.error)
        result.duration = timer.elapsed
        return self.record(context, result)
