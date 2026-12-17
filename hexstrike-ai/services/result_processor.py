"""Parsers and normalizers that turn tool output into structured data."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence

from core.context import Evidence, Finding, Severity

_NMAP_LINE = re.compile(r"^(\d{1,5})/(tcp|udp)\s+(open\|filtered|open|filtered|closed)\s+(\S+)\s*(.*)$")


def parse_nmap_ports(text: str) -> List[Dict[str, Any]]:
    ports: List[Dict[str, Any]] = []
    for raw in text.splitlines():
        match = _NMAP_LINE.match(raw.strip())
        if not match:
            continue
        port, proto, state, service, version = match.groups()
        ports.append(
            {
                "port": int(port),
                "protocol": proto,
                "state": state,
                "service": service,
                "version": version.strip(),
            }
        )
    return ports


def parse_nuclei_jsonl(text: str) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            findings.append(item)
    return findings


_FFUF_LINE = re.compile(
    r"^(?P<url>\S+)\s+\[Status:\s*(?P<status>\d+),\s*Size:\s*(?P<size>\d+)"
)


def parse_ffuf_silent(text: str) -> List[Dict[str, Any]]:
    """Parse silent ffuf output lines into url, status and size records."""
    matches: List[Dict[str, Any]] = []
    for raw in text.splitlines():
        match = _FFUF_LINE.search(raw.strip())
        if not match:
            continue
        matches.append(
            {
                "url": match.group("url"),
                "status": int(match.group("status")),
                "size": int(match.group("size")),
            }
        )
    return matches


def parse_subfinder_jsonl(text: str) -> List[Dict[str, Any]]:
    """Parse subfinder JSONL output into host records."""
    hosts: List[Dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict) and item.get("host"):
            hosts.append(
                {
                    "host": str(item["host"]),
                    "source": str(item.get("source") or ""),
                    "ip": str(item.get("ip") or ""),
                }
            )
    return hosts


def severity_from_value(value: Any) -> Severity:
    if isinstance(value, Severity):
        return value
    if isinstance(value, (int, float)):
        return severity_from_cvss(float(value))
    text = str(value or "").strip().lower()
    aliases = {
        "critical": Severity.CRITICAL,
        "high": Severity.HIGH,
        "medium": Severity.MEDIUM,
        "moderate": Severity.MEDIUM,
        "low": Severity.LOW,
        "info": Severity.INFO,
        "informational": Severity.INFO,
        "unknown": Severity.INFO,
    }
    return aliases.get(text, Severity.INFO)


def severity_from_cvss(score: float) -> Severity:
    if score >= 9.0:
        return Severity.CRITICAL
    if score >= 7.0:
        return Severity.HIGH
    if score >= 4.0:
        return Severity.MEDIUM
    if score > 0.0:
        return Severity.LOW
    return Severity.INFO


def finding_from_nuclei_item(item: Dict[str, Any], target: str) -> Finding:
    """Convert one nuclei JSON record into a normalized finding."""
    info = item.get("info") if isinstance(item.get("info"), dict) else {}
    template_id = item.get("template-id") or item.get("templateID") or "unknown-template"
    classification = info.get("classification") if isinstance(info.get("classification"), dict) else {}
    cwe = tuple(str(c) for c in (classification.get("cwe-id") or []) if c)
    cve = tuple(str(c) for c in (classification.get("cve-id") or []) if c)
    matched = item.get("matched-at") or item.get("host") or target
    return Finding(
        title=f"{info.get('name') or template_id}",
        severity=severity_from_value(info.get("severity")),
        module="vulnerability_research",
        target=target,
        description=info.get("description") or f"Nuclei template {template_id} matched",
        confidence=0.75,
        evidence=[
            Evidence(
                kind="tool_output",
                description=f"nuclei template {template_id} matched at {matched}",
                data={"template_id": template_id, "matched_at": matched, "matcher": item.get("matcher-name")},
                source="nuclei",
            )
        ],
        cwe=cwe,
        cve=cve,
        remediation=info.get("remediation") or "",
        status="unverified",
        metadata={"template_id": template_id, "location": str(matched)},
    )


def dedupe_findings(findings: Iterable[Finding]) -> List[Finding]:
    unique: Dict[str, Finding] = {}
    for finding in findings:
        current = unique.get(finding.fingerprint)
        if current is None:
            unique[finding.fingerprint] = finding
            continue
        current.confidence = max(current.confidence, finding.confidence)
        if finding.severity.rank > current.severity.rank:
            current.severity = finding.severity
        current.evidence.extend(finding.evidence)
    return list(unique.values())


def correlate_findings(findings: Sequence[Finding]) -> Dict[str, Any]:
    """Group findings by target and weakness class for correlation reporting."""
    by_target: Dict[str, List[Finding]] = {}
    by_cwe: Dict[str, List[str]] = {}
    for finding in findings:
        by_target.setdefault(finding.target or "unspecified", []).append(finding)
        for cwe in finding.cwe:
            by_cwe.setdefault(cwe, []).append(finding.id)
    chains = []
    for target, group in by_target.items():
        high = [f for f in group if f.severity.rank >= Severity.HIGH.rank]
        if len(high) >= 2:
            chains.append(
                {
                    "target": target,
                    "theme": "multiple high impact findings on one target",
                    "finding_ids": [f.id for f in high],
                    "confidence": round(min(0.9, sum(f.confidence for f in high) / (len(high) + 1)), 2),
                }
            )
    return {
        "targets": len(by_target),
        "weakness_classes": {cwe: ids for cwe, ids in by_cwe.items()},
        "correlated_groups": chains,
        "duplicates_removed": 0,
    }


def truncate_list(values: Iterable[Any], limit: int = 200) -> List[Any]:
    items = list(values)
    if len(items) <= limit:
        return items
    return items[:limit] + [f"... {len(items) - limit} more items omitted"]


def first_lines(text: str, limit: int = 20) -> List[str]:
    return [line for line in text.splitlines()[:limit] if line.strip()]


def safe_int(value: Any, default: Optional[int] = None) -> Optional[int]:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default
