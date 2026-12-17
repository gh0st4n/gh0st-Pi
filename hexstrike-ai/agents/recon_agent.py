"""ReconAgent: asset discovery with a passive and an approved active phase."""

from __future__ import annotations

from typing import Any, Dict, Optional

from agents.base import BaseAgent
from core import approval as approval_gate
from core.context import AnalysisContext
from core.exceptions import ValidationError


class ReconAgent(BaseAgent):
    name = "recon"
    domain = "reconnaissance"
    description = "DNS, HTTP fingerprinting and authorized port discovery."
    module_names = ("reconnaissance",)
    allowed_tools = ("nmap", "subfinder")

    def execute(self, context: AnalysisContext, options: Dict[str, Any]) -> Dict[str, Any]:
        target = options.get("target") or context.target
        if not target:
            raise ValidationError("A target is required for reconnaissance")
        module = self.modules[self.module_names[0]]
        data: Dict[str, Any] = {}
        errors = []
        next_actions = []

        passive = module.passive(context, target, options)
        data["passive"] = passive.to_dict()
        errors.extend(passive.errors)

        if options.get("subdomains"):
            subdomains = module.subdomains(context, target, options)
            data["subdomains"] = subdomains.to_dict()
            errors.extend(subdomains.errors)
            found = subdomains.data.get("subdomains") or []
            if found:
                next_actions.append(
                    f"Confirm the {len(found)} discovered subdomains belong to the authorized scope."
                )
        else:
            data["subdomains"] = (
                "skipped: pass subdomains=true for passive subdomain discovery"
            )

        if options.get("active"):
            approval_gate.require(context.settings, context.approval, approval_gate.ACTIVE_TESTING)
            active = module.active(context, target, options)
            data["active"] = active.to_dict()
            errors.extend(active.errors)
            if active.data.get("open_ports"):
                next_actions.append("Review each open port and confirm the service is intended.")
        else:
            data["active"] = "skipped: pass active=true with approval for port discovery"
            next_actions.append("Request approval before active port scanning.")

        if options.get("browser"):
            browser = self.run_browser_recon(context, target, options)
            data["browser"] = browser
            if browser.get("error"):
                errors.append(f"Browser reconnaissance skipped: {browser['error']}")
            else:
                recon_data = browser.get("data") or {}
                next_actions.append(
                    "Review the browser endpoint list: "
                    f"{len(recon_data.get('endpoints') or [])} path(s) discovered."
                )
        else:
            data["browser"] = "skipped: pass browser=true for Firefox rendering and link discovery"

        if not isinstance(data.get("passive"), dict) or data["passive"].get("errors"):
            next_actions.append("Check that the target is reachable and in scope.")
        return {**data, "errors": errors, "next_actions": next_actions}
