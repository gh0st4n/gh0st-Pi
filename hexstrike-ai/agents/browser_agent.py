"""BrowserAgent: Firefox driven browser automation and evidence collection.

The agent follows the platform workflow: validate scope, check dependencies,
open one isolated session, navigate, interact, collect evidence, analyse, hand
findings to the domain agents and close the session.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from agents.base import BaseAgent
from core import approval as approval_gate
from core.context import AnalysisContext
from core.exceptions import ApprovalRequired, BrowserUnavailable, ValidationError

MODES = ("recon", "security", "auth", "interaction", "full")
DEFAULT_MODE = "security"
LOGIN_KEYS = (
    "form_selector",
    "username_selector",
    "password_selector",
    "submit_selector",
    "username",
    "password",
)


class BrowserAgent(BaseAgent):
    name = "browser"
    domain = "browser_automation"
    description = (
        "Firefox reconnaissance, form interaction, authentication flow review, "
        "client-side security analysis and evidence collection."
    )
    module_names = ("browser_automation",)
    allowed_tools = ()

    def execute(self, context: AnalysisContext, options: Dict[str, Any]) -> Dict[str, Any]:
        module = self.modules.get(self.module_names[0])
        if module is None:
            raise ValidationError("The browser_automation module is not registered")

        target = str(options.get("target") or context.target or "").strip()
        mode = str(options.get("mode") or DEFAULT_MODE).lower()
        if mode not in MODES:
            raise ValidationError(
                f"Unknown browser mode '{mode}'",
                details={"allowed": list(MODES)},
            )
        # 2. scope and authorization
        if target:
            module.enforce_scope(context, target)
        elif not options.get("session_id"):
            raise ValidationError("A target URL is required for browser automation")

        # 3. dependency check without failing the platform
        diagnostics = module.manager.diagnostics(refresh=True)
        if not diagnostics.get("available"):
            return {
                "status": "failed",
                "errors": [
                    "Browser automation is unavailable: "
                    + "; ".join(
                        filter(None, [
                            None if diagnostics["selenium"]["available"]
                            else "Selenium is not installed",
                            None if diagnostics["firefox"]["found"]
                            else "Firefox was not found",
                            None if (diagnostics["geckodriver"]["found"]
                                     or module.config.geckodriver.auto_download)
                            else "GeckoDriver was not found and auto_download is off",
                        ])
                    )
                ],
                "diagnostics": diagnostics,
                "next_actions": [
                    "Install Firefox and GeckoDriver, then set browser.firefox.binary_path "
                    "and browser.geckodriver.path in config/browser.yaml.",
                    "Use the web_security or api_security agent for HTTP only testing in the "
                    "meantime; browser automation does not replace it.",
                ],
            }

        session: Any = None
        created = False
        data: Dict[str, Any] = {
            "target": target,
            "mode": mode,
            "diagnostics": {
                "firefox": diagnostics["firefox"]["version"],
                "geckodriver": diagnostics["geckodriver"]["version"],
                "selenium": diagnostics["selenium"]["version"],
                "compatibility": diagnostics["compatibility"],
            },
            "phases": {},
        }
        errors: List[str] = []
        next_actions: List[str] = []
        keep_session = bool(options.get("keep_session"))
        step_options = dict(options)
        step_options["keep_session"] = True

        try:
            # 4-6. isolated session and navigation
            session, created = module.open_session(context, step_options, target)
            data["session"] = session.info()
            data["environment"] = session.metadata
            data["network_capabilities"] = session.monitor.capabilities()
            data["phases"]["navigate"] = {
                "url": session.page_info()["url"],
                "title": session.page_info()["title"],
            }

            # 7. requested interactions
            if mode in ("recon", "security", "full"):
                recon = module.recon(context, target, step_options)
                data["phases"]["recon"] = {
                    "success": recon.success,
                    "summary": self._recon_summary(recon.data),
                    "evidence": (recon.data.get("evidence") or {}).get("artifacts", {}),
                    "errors": recon.errors,
                }
                errors.extend(recon.errors)

            if options.get("login"):
                login = self._login(context, module, session, options.get("login"))
                data["phases"]["login"] = login
                if login.get("error"):
                    errors.append(login["error"])

            if options.get("steps"):
                outcome = module.interact(context, {**step_options, "target": target,
                                                    "steps": options["steps"]})
                data["phases"]["interaction"] = {
                    "success": outcome.success,
                    "steps": outcome.data.get("steps", []),
                    "evidence": outcome.data.get("evidence", {}),
                    "errors": outcome.errors,
                }
                errors.extend(outcome.errors)

            # 8-9. analysis with evidence
            if mode in ("security", "auth", "full") and target:
                analysis = module.analyze(context, target, step_options)
                data["phases"]["analysis"] = {
                    "success": analysis.success,
                    "checks": sorted((analysis.data.get("checks") or {}).keys()),
                    "findings": len(analysis.findings),
                    "evidence": analysis.data.get("evidence", {}),
                    "observed_endpoints": analysis.data.get("observed_endpoints", [])[:50],
                    "errors": analysis.errors,
                }
                data["findings"] = [finding.to_dict() for finding in analysis.findings]
                errors.extend(analysis.errors)

            # 10. handoff to the other agents
            data["handoff"] = self._handoff(context, data)
            next_actions.extend(self._next_actions(context, data))
        except ApprovalRequired as exc:
            errors.append(exc.message)
            next_actions.append(
                "Send an approval token that grants 'sensitive_browser_action' for form "
                "submission or script execution."
            )
            data["approval_required"] = True
        finally:
            # 12. release the browser resource
            if session is not None and not keep_session:
                data["cleanup"] = module.close_session(context, session.id)
            elif session is not None:
                data["session_kept"] = session.id
                next_actions.append(
                    f"Call browser_stop with session_id {session.id} when the session is no "
                    "longer needed."
                )

        if any(phase.get("errors") for phase in data["phases"].values() if isinstance(phase, dict)):
            next_actions.append("Review phase errors; a missing dependency or a blocked URL "
                                "stops only that phase.")
        return {**data, "errors": errors, "next_actions": next_actions}

    # -- helpers ----------------------------------------------------------
    @staticmethod
    def _recon_summary(data: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "links": (data.get("links") or {}).get("count"),
            "external_links": (data.get("links") or {}).get("external_count"),
            "forms": (data.get("forms") or {}).get("count"),
            "inputs": (data.get("inputs") or {}).get("count"),
            "scripts_external": (data.get("scripts") or {}).get("external_count"),
            "endpoints": len(data.get("endpoints") or []),
            "technologies": (data.get("technologies") or {}).get("framework_signals"),
            "robots_status": (data.get("robots") or {}).get("status_code"),
            "sitemap_urls": len((data.get("sitemap") or {}).get("urls") or []),
        }

    def _login(self, context: AnalysisContext, module: Any, session: Any,
               login: Any) -> Dict[str, Any]:
        """Fill and submit a login form. Needs sensitive action approval."""
        if not isinstance(login, dict):
            return {"error": "options.login must be an object"}
        missing = [key for key in ("username", "password") if not login.get(key)]
        if missing:
            return {"error": f"options.login is missing: {', '.join(missing)}"}
        approval_gate.require(
            module.settings, context.approval, approval_gate.SENSITIVE_BROWSER_ACTION
        )
        steps = []
        if login.get("username_selector"):
            steps.append(("browser_fill", {
                "selector": login["username_selector"],
                "value": login["username"],
                "sensitive": True,
            }))
        if login.get("password_selector"):
            steps.append(("browser_fill", {
                "selector": login["password_selector"],
                "value": login["password"],
                "sensitive": True,
            }))
        submit_target = login.get("submit_selector") or login.get("form_selector") or "form"
        steps.append(("browser_submit", {"selector": submit_target}))
        performed: List[Dict[str, Any]] = []
        for operation, params in steps:
            outcome = module.tools.run(operation, params, context=context,
                                       session_id=session.id)
            performed.append({
                "operation": operation,
                "status": outcome["status"],
                "success": outcome["success"],
                "error": outcome["error"],
            })
            if not outcome["success"]:
                return {
                    "executed": False,
                    "steps": performed,
                    "error": f"Login step '{operation}' {outcome['status']}: "
                             f"{outcome['error']['message']}",
                }
        cookies = session.cookies(include_values=False)
        return {
            "executed": True,
            "steps": performed,
            "post_login_url": session.page_info()["url"],
            "cookies_count": cookies["count"],
            "cookie_names": [cookie.get("name") for cookie in cookies["cookies"]],
            "credentials_logged": False,
            "next_steps": [
                "Compare authenticated and unauthenticated responses to find access "
                "control gaps.",
                "Check session expiration with two authenticated sessions.",
            ],
        }

    @staticmethod
    def _handoff(context: AnalysisContext, data: Dict[str, Any]) -> Dict[str, Any]:
        browser_findings = [
            finding for finding in context.findings if finding.module == "browser_automation"
        ]
        return {
            "findings_recorded": len(browser_findings),
            "artifacts": list(context.artifacts),
            "for_agents": {
                "recon": "Reuse data.phases.recon for pages, links, forms and endpoints.",
                "web_security": "Reuse data.findings for client-side checks and validate each "
                                "observation with HTTP evidence.",
                "api_security": "Reuse data.phases.analysis.observed_endpoints for the API "
                                "surface the frontend calls.",
                "bug_bounty": "Attach the screenshot and DOM snapshot as reproduction evidence.",
                "report": "The artifacts and finding timestamps are already on the context.",
            },
            "note": "Browser evidence supports a finding; it does not prove exploitation.",
        }

    @staticmethod
    def _next_actions(context: AnalysisContext, data: Dict[str, Any]) -> List[str]:
        actions: List[str] = []
        phases = data.get("phases") or {}
        if phases.get("recon"):
            actions.append(
                "Pass the discovered endpoints to the api_security agent for API level testing."
            )
        analysis = phases.get("analysis") or {}
        if analysis:
            actions.append(
                "Run the web_security agent to confirm header and CORS observations over HTTP."
            )
        if any(finding.status == "unverified" for finding in context.findings):
            actions.append(
                "Reproduce each browser finding manually; automated signals stay unverified."
            )
        if not analysis:
            actions.append("Use mode='security' or mode='full' to collect client-side analysis.")
        return actions


__all__ = ["BrowserAgent"]
