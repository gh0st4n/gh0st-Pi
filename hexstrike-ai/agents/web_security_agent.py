"""WebSecurityAgent: web application security assessment."""

from __future__ import annotations

from typing import Any, Dict

from agents.base import BaseAgent
from core.context import AnalysisContext
from core.exceptions import ValidationError


class WebSecurityAgent(BaseAgent):
    name = "web_security"
    domain = "web_security"
    description = "Security headers, CORS, cookies, path discovery and injection probes."
    module_names = ("web_security",)
    allowed_tools = ("ffuf",)

    def execute(self, context: AnalysisContext, options: Dict[str, Any]) -> Dict[str, Any]:
        target = options.get("target") or context.target
        if not target:
            raise ValidationError("A target URL is required for web security testing")
        module = self.modules[self.module_names[0]]
        result = module.analyze(context, target, options)
        next_actions = []
        if not options.get("active"):
            next_actions.append("Request active testing approval to enumerate paths and probe reflections.")
        next_actions.extend(result.data.get("manual_checks", []))

        data: Dict[str, Any] = {"module_result": result.to_dict()}
        errors = list(result.errors)
        if options.get("browser"):
            browser = self.run_browser_analysis(context, target, options)
            data["browser"] = browser
            if browser.get("error"):
                errors.append(f"Browser analysis skipped: {browser['error']}")
            else:
                next_actions.append(
                    "Compare the browser findings with the HTTP findings before reporting; "
                    "browser observation alone is not proof."
                )
        else:
            data["browser"] = "skipped: pass browser=true for DOM and client-side analysis"
        return {
            **data,
            "errors": errors,
            "next_actions": next_actions,
        }
