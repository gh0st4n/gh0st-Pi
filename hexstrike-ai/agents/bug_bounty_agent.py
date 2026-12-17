"""BugBountyAgent: scope driven workflow across recon, web checks and dedupe."""

from __future__ import annotations

from typing import Any, Dict

from agents.base import BaseAgent
from core.context import AnalysisContext
from core.exceptions import ValidationError


class BugBountyAgent(BaseAgent):
    name = "bug_bounty"
    domain = "bug_bounty"
    description = "Scope validation, asset discovery, web assessment and duplicate detection."
    module_names = ("bug_bounty",)
    allowed_tools = ("nmap",)

    def execute(self, context: AnalysisContext, options: Dict[str, Any]) -> Dict[str, Any]:
        target = options.get("target") or context.target
        if not target:
            raise ValidationError("A target is required for the bug bounty workflow")
        if not options.get("scope") and not options.get("scope_file"):
            return {
                "status": "rejected",
                "errors": [
                    "A scope document is required. Pass scope with in_scope/out_of_scope "
                    "or scope_file with a YAML scope document."
                ],
                "next_actions": ["Load the program scope before testing."],
            }
        module = self.modules[self.module_names[0]]
        result = module.run(context, target, options)
        next_actions = list(result.data.get("next_steps", []))
        next_actions.append("Attach request and response evidence for every report item.")
        errors = list(result.errors)
        browser_phase: Any = "skipped: pass browser=true for browser-based recon"
        if options.get("browser") and result.success:
            browser = self.run_browser_recon(context, target, options)
            browser_phase = browser
            if browser.get("error"):
                errors.append(f"Browser recon skipped: {browser['error']}")
            else:
                next_actions.append(
                    "Attach the browser screenshot and DOM snapshot to each report item."
                )
        return {
            "status": "completed" if result.success else "rejected",
            "module_result": result.to_dict(),
            "browser": browser_phase,
            "errors": errors,
            "next_actions": next_actions,
        }
