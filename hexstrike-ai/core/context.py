"""Execution and shared analysis context passed between modules and agents."""

from __future__ import annotations

import hashlib
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from core.exceptions import ValidationError


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"

    @classmethod
    def parse(cls, value: str) -> "Severity":
        try:
            return cls(str(value).strip().lower())
        except ValueError as exc:
            raise ValidationError(f"Invalid severity: {value!r}") from exc

    @property
    def rank(self) -> int:
        return {"info": 1, "low": 2, "medium": 3, "high": 4, "critical": 5}[self.value]


@dataclass
class Evidence:
    """A verifiable observation behind a finding."""

    kind: str
    description: str
    data: Dict[str, Any] = field(default_factory=dict)
    source: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "description": self.description,
            "data": self.data,
            "source": self.source,
        }


@dataclass
class Finding:
    """Evidence based security finding. No finding without evidence."""

    title: str
    severity: Severity
    module: str
    target: str = ""
    description: str = ""
    confidence: float = 0.5
    evidence: List[Evidence] = field(default_factory=list)
    cwe: Tuple[str, ...] = ()
    cve: Tuple[str, ...] = ()
    remediation: str = ""
    status: str = "unverified"
    metadata: Dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    def __post_init__(self) -> None:
        self.severity = Severity.parse(self.severity.value if isinstance(self.severity, Severity) else self.severity)
        self.confidence = float(self.confidence)
        if not 0.0 <= self.confidence <= 1.0:
            raise ValidationError("Finding confidence must be between 0.0 and 1.0")
        if not self.title.strip():
            raise ValidationError("Finding title must not be empty")
        if self.status not in ("unverified", "validated", "false_positive", "accepted_risk"):
            raise ValidationError(f"Invalid finding status: {self.status}")
        self.evidence = [e if isinstance(e, Evidence) else Evidence(**e) for e in self.evidence]

    @property
    def fingerprint(self) -> str:
        parts = "|".join((self.module, self.title.lower().strip(), self.target.lower().strip(),
                          self.metadata.get("location", "")))
        return hashlib.sha256(parts.encode("utf-8")).hexdigest()[:16]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "fingerprint": self.fingerprint,
            "title": self.title,
            "severity": self.severity.value,
            "confidence": round(self.confidence, 2),
            "module": self.module,
            "target": self.target,
            "description": self.description,
            "evidence": [item.to_dict() for item in self.evidence],
            "cwe": list(self.cwe),
            "cve": list(self.cve),
            "remediation": self.remediation,
            "status": self.status,
            "metadata": self.metadata,
            "created_at": self.created_at,
        }


@dataclass
class ToolRecord:
    """Summary of one tool execution, recorded on the shared context."""

    tool: str
    success: bool
    duration: float
    cached: bool = False
    available: bool = True
    error: Optional[str] = None
    artifact: Optional[str] = None


class AnalysisContext:
    """Shared state: findings, tool records, artifacts and scope."""

    def __init__(
        self,
        *,
        target: str = "",
        settings: Any = None,
        scope: Any = None,
        allowed_tools: Optional[Sequence[str]] = None,
        run_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        approval: Any = None,
    ) -> None:
        self.run_id = run_id or uuid.uuid4().hex[:16]
        self.target = target
        self.settings = settings
        self.scope = scope
        self.allowed_tools = frozenset(allowed_tools) if allowed_tools else None
        self.metadata: Dict[str, Any] = dict(metadata or {})
        self.findings: List[Finding] = []
        self.tool_records: List[ToolRecord] = []
        self.module_results: Dict[str, Dict[str, Any]] = {}
        self.notes: List[str] = []
        self.artifacts: List[str] = []
        self.approval: Any = approval
        self.started_at = datetime.now(timezone.utc)
        self._lock = threading.RLock()

    # -- findings ---------------------------------------------------------
    def add_finding(self, finding: Finding, *, dedupe: bool = True) -> Optional[Finding]:
        with self._lock:
            if dedupe:
                for existing in self.findings:
                    if existing.fingerprint == finding.fingerprint:
                        # Keep the strongest evidence and confidence.
                        existing.confidence = max(existing.confidence, finding.confidence)
                        if finding.severity.rank > existing.severity.rank:
                            existing.severity = finding.severity
                        existing.evidence.extend(finding.evidence)
                        return existing
            self.findings.append(finding)
            return finding

    def add_findings(self, findings: Iterable[Finding]) -> None:
        for finding in findings:
            self.add_finding(finding)

    def findings_by_severity(self, severity: Severity) -> List[Finding]:
        return [f for f in self.findings if f.severity == severity]

    def findings_for_module(self, module: str) -> List[Finding]:
        return [f for f in self.findings if f.module == module]

    @property
    def max_confidence(self) -> float:
        return max((f.confidence for f in self.findings), default=0.0)

    # -- execution bookkeeping -------------------------------------------
    def record_tool(self, record: ToolRecord) -> None:
        with self._lock:
            self.tool_records.append(record)

    def record_module(self, name: str, result: Dict[str, Any]) -> None:
        with self._lock:
            self.module_results[name] = result

    def note(self, message: str) -> None:
        with self._lock:
            self.notes.append(message)

    def add_artifact(self, path: Path) -> str:
        path = Path(path)
        with self._lock:
            self.artifacts.append(str(path))
        return str(path)

    def tool_allowed(self, name: str) -> bool:
        return self.allowed_tools is None or name in self.allowed_tools

    def summary(self) -> Dict[str, Any]:
        counts = {sev.value: len(self.findings_by_severity(sev)) for sev in Severity}
        ranked = sorted(self.findings, key=lambda f: (f.severity.rank, f.confidence), reverse=True)
        return {
            "run_id": self.run_id,
            "target": self.target,
            "started_at": self.started_at.isoformat(timespec="seconds"),
            "findings_total": len(self.findings),
            "counts_by_severity": counts,
            "top_findings": [f.to_dict() for f in ranked[:10]],
            "tools_run": len(self.tool_records),
            "tools": [record.__dict__ for record in self.tool_records],
            "modules": self.module_results,
            "artifacts": list(self.artifacts),
            "notes": list(self.notes),
        }
