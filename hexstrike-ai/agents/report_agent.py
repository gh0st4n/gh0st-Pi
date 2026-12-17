"""ReportAgent: technical report generation from the shared context."""

from __future__ import annotations

from typing import Any, Dict

from agents.base import BaseAgent
from core.context import AnalysisContext


class ReportAgent(BaseAgent):
    name = "report"
    domain = "reporting"
    description = "Markdown and JSON report generation with evidence and limitations."
    module_names = ()
    allowed_tools = ()

    def execute(self, context: AnalysisContext, options: Dict[str, Any]) -> Dict[str, Any]:
        if self.reporter is None:
            return {"status": "failed", "errors": ["Report generator is not configured"]}
        fmt = str(options.get("format", "markdown")).lower()
        if fmt not in ("markdown", "json"):
            fmt = "markdown"
        path = self.reporter.write(context, fmt)
        data: Dict[str, Any] = {"artifact": str(path), "format": fmt}
        if fmt == "markdown":
            data["preview"] = self.reporter.to_markdown(context)[:4000]
        else:
            data["report"] = self.reporter.to_json(context)["report"]
        next_actions = []
        if any(f.status == "unverified" for f in context.findings):
            next_actions.append("Mark findings validated only after reproduction.")
        return {**data, "next_actions": next_actions}
