"""Markdown and JSON report generation from an analysis context."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from core.context import AnalysisContext, Severity
from services.logging import RedactionFilter


class ReportGenerator:
    def __init__(self, settings) -> None:
        self.settings = settings
        self.redactor = RedactionFilter(settings.secret_values)

    def to_json(self, context: AnalysisContext) -> Dict[str, Any]:
        summary = context.summary()
        return {
            "report": {
                "tool": "HexStrike AI modular platform",
                "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "run_id": context.run_id,
                "target": context.target,
                "authorized_scope": self._scope_description(context),
                "summary": summary,
                "findings": [finding.to_dict() for finding in context.findings],
                "limitations": self._limitations(context),
            }
        }

    @staticmethod
    def _scope_description(context: AnalysisContext) -> str:
        if context.metadata.get("scope_note"):
            return str(context.metadata["scope_note"])
        return "Target supplied by the operator; scope enforced by the platform policy."

    @staticmethod
    def _limitations(context: AnalysisContext) -> List[str]:
        unverified = [f for f in context.findings if f.status == "unverified"]
        limitations = []
        if unverified:
            limitations.append(
                f"{len(unverified)} finding(s) are unverified. They come from automated signals "
                "and need manual review before they are reported as vulnerabilities."
            )
        skipped = sorted({note for note in context.notes if note.startswith("Skipped tool")})
        limitations.extend(skipped)
        limitations.append("Testing was limited to tools that are installed and enabled.")
        return limitations

    def to_markdown(self, context: AnalysisContext) -> str:
        lines: List[str] = []
        lines.append(f"# Security Assessment Report: {context.target or 'unspecified target'}")
        lines.append("")
        lines.append(f"- Run ID: `{context.run_id}`")
        lines.append(f"- Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
        lines.append(f"- Scope: {self._scope_description(context)}")
        lines.append("")
        counts = {severity.value: len(context.findings_by_severity(severity)) for severity in Severity}
        lines.append("## Summary")
        lines.append("")
        lines.append("| Severity | Count |")
        lines.append("| --- | --- |")
        for severity in reversed(list(Severity)):
            lines.append(f"| {severity.value} | {counts[severity.value]} |")
        lines.append("")
        if not context.findings:
            lines.append("No findings were produced by the executed checks.")
            lines.append("")
        else:
            lines.append("## Findings")
            lines.append("")
            for index, finding in enumerate(
                sorted(context.findings, key=lambda f: (f.severity.rank, f.confidence), reverse=True), start=1
            ):
                lines.append(f"### {index}. {finding.title}")
                lines.append("")
                lines.append(f"- Severity: **{finding.severity.value}**")
                lines.append(f"- Confidence: {finding.confidence:.0%}")
                lines.append(f"- Module: `{finding.module}`")
                lines.append(f"- Status: {finding.status}")
                if finding.cwe:
                    lines.append(f"- CWE: {', '.join(finding.cwe)}")
                if finding.description:
                    lines.append(f"- Detail: {finding.description}")
                if finding.remediation:
                    lines.append(f"- Remediation: {finding.remediation}")
                for evidence in finding.evidence:
                    lines.append(
                        f"- Evidence ({evidence.kind}): {evidence.description}"
                        f" `{json.dumps(evidence.data, default=str)[:400]}`"
                    )
                lines.append("")
        tools = [record for record in context.tool_records]
        if tools:
            lines.append("## Tool Execution")
            lines.append("")
            lines.append("| Tool | Success | Duration (s) | Cached |")
            lines.append("| --- | --- | --- | --- |")
            for record in tools:
                lines.append(
                    f"| {record.tool} | {record.success} | {record.duration:.2f} | {record.cached} |"
                )
            lines.append("")
        limitations = self._limitations(context)
        if limitations:
            lines.append("## Limitations")
            lines.append("")
            for item in limitations:
                lines.append(f"- {item}")
            lines.append("")
        if context.artifacts:
            lines.append("## Artifacts")
            lines.append("")
            for artifact in context.artifacts:
                lines.append(f"- `{artifact}`")
            lines.append("")
        return self.redactor.redact("\n".join(lines))

    def write(self, context: AnalysisContext, fmt: str = "markdown") -> Path:
        self.settings.ensure_dirs()
        if fmt == "json":
            path = self.settings.artifacts_dir / f"{context.run_id}-report.json"
            path.write_text(json.dumps(self.to_json(context), indent=2, default=str), encoding="utf-8")
        else:
            path = self.settings.artifacts_dir / f"{context.run_id}-report.md"
            path.write_text(self.to_markdown(context), encoding="utf-8")
        context.add_artifact(path)
        return path
