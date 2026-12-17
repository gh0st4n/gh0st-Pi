"""APISecurityAgent: REST and GraphQL security assessment."""

from __future__ import annotations

from typing import Any, Dict

from agents.base import BaseAgent
from core.context import AnalysisContext
from core.exceptions import ValidationError


class APISecurityAgent(BaseAgent):
    name = "api_security"
    domain = "api_security"
    description = "OpenAPI discovery, GraphQL introspection and JWT analysis."
    module_names = ("api_security",)
    allowed_tools = ()

    def execute(self, context: AnalysisContext, options: Dict[str, Any]) -> Dict[str, Any]:
        target = options.get("target") or context.target
        if not target and not options.get("jwt"):
            raise ValidationError("Provide an API URL, or a JWT for offline token analysis")
        module = self.modules[self.module_names[0]]
        result = module.analyze(context, target, options)
        next_actions = []
        if not options.get("jwt"):
            next_actions.append("Supply a captured JWT for algorithm and claim analysis.")
        if not options.get("rate_limit"):
            next_actions.append("Request approval for rate limit assessment.")
        next_actions.append("Test object level authorization with two authorized accounts.")
        data: Dict[str, Any] = {"module_result": result.to_dict()}
        errors = list(result.errors)
        if options.get("browser") and target:
            browser = self.run_browser_analysis(context, target, options)
            browser_data = (browser.get("data") or {}) if not browser.get("error") else {}
            browser["frontend_api_candidates"] = browser_data.get("observed_endpoints", [])
            data["browser"] = browser
            if browser.get("error"):
                errors.append(f"Browser API observation skipped: {browser['error']}")
            else:
                network = (browser_data.get("checks") or {}).get("network") or {}
                data["frontend_domains"] = list((network.get("domains") or {}).keys())
                next_actions.append(
                    "Test the endpoints the frontend calls; the browser shows them, the API "
                    "module must validate each one."
                )
        return {
            **data,
            "errors": errors,
            "next_actions": next_actions,
        }
