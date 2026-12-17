"""MCP tool registration. Interface only: every call goes to the platform API."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from mcp_layer.client import PlatformClient


def register_platform_tools(mcp: Any, client: PlatformClient) -> None:
    """Register platform tools on a FastMCP instance."""

    @mcp.tool()
    def hexstrike_health() -> Dict[str, Any]:
        """Check the modular HexStrike platform, its tools, modules and agents."""
        return client.health()

    @mcp.tool()
    def hexstrike_tools() -> Dict[str, Any]:
        """List integrated tools with availability, risk level and parameters."""
        return client.info()

    @mcp.tool()
    def run_security_agent(agent: str, target: str = "", options_json: str = "",
                           approval_token: str = "", ai: bool = False) -> Dict[str, Any]:
        """Run a specialized agent (recon, reverse_engineering, web_security, api_security,
        browser, bug_bounty, vulnerability_research, exploit_research, report).

        options_json is a JSON object string, for example {"active": true}. Pass
        {"browser": true} to let recon, web_security, api_security or bug_bounty use
        the shared Firefox service. Active tests and exploit execution need an
        approval token. Set ai=true to add an analysis from the shared gh0st-Pi
        Task Router; {"ai": {"local_only": true}} keeps that request local-only.
        """
        try:
            options: Dict[str, Any] = json.loads(options_json) if options_json.strip() else {}
        except json.JSONDecodeError as exc:
            return {"success": False, "error": f"options_json is not valid JSON: {exc}"}
        if not isinstance(options, dict):
            return {"success": False, "error": "options_json must encode an object"}
        if ai:
            options.setdefault("ai", True)
        return client.run_agent(
            agent,
            target,
            options=options,
            approval_token=approval_token or None,
        )

    @mcp.tool()
    def analyze_binary(binary_path: str, run_gdb: bool = False, approval_token: str = "") -> Dict[str, Any]:
        """Analyze a local binary: metadata, protections, strings, imports and functions."""
        options: Dict[str, Any] = {"binary": binary_path}
        if run_gdb:
            options["run_gdb"] = True
            options["approvals"] = ["exploit_execution"]
        return client.run_agent(
            "reverse_engineering",
            binary_path,
            options=options,
            approval_token=approval_token or None,
        )

    @mcp.tool()
    def assess_web_target(url: str, active: bool = False, approval_token: str = "") -> Dict[str, Any]:
        """Assess a web target: headers, CORS, cookies, and with approval path discovery."""
        options: Dict[str, Any] = {}
        if active:
            options["active"] = True
            options["approvals"] = ["active_testing"]
        return client.run_agent("web_security", url, options=options,
                                approval_token=approval_token or None)

    @mcp.tool()
    def assess_api_target(url: str = "", jwt_token: str = "", rate_limit: bool = False,
                          approval_token: str = "") -> Dict[str, Any]:
        """Assess an API: OpenAPI discovery, GraphQL introspection and JWT analysis."""
        options: Dict[str, Any] = {}
        if jwt_token:
            options["jwt"] = jwt_token
        if rate_limit:
            options["rate_limit"] = True
            options["approvals"] = ["active_testing"]
        return client.run_agent("api_security", url, options=options,
                                approval_token=approval_token or None)

    @mcp.tool()
    def run_bug_bounty_workflow(target: str, scope_json: str, active: bool = False,
                                approval_token: str = "") -> Dict[str, Any]:
        """Run the scope driven bug bounty workflow.

        scope_json must contain in_scope and out_of_scope lists, for example
        {"in_scope": ["*.example.com"], "out_of_scope": ["admin.example.com"]}.
        """
        try:
            scope = json.loads(scope_json) if scope_json.strip() else {}
        except json.JSONDecodeError as exc:
            return {"success": False, "error": f"scope_json is not valid JSON: {exc}"}
        if not isinstance(scope, dict) or not scope.get("in_scope"):
            return {"success": False, "error": "scope_json needs an in_scope list"}
        options: Dict[str, Any] = {"scope": scope}
        if active:
            options["active"] = True
            options["approvals"] = ["active_testing"]
        return client.run_agent("bug_bounty", target, options=options,
                                approval_token=approval_token or None)

    @mcp.tool()
    def browser_control(operation: str, params_json: str = "", target: str = "",
                        approvals_csv: str = "", approval_token: str = "") -> Dict[str, Any]:
        """Run one Firefox browser operation.

        Operations: browser_check, browser_start, browser_stop, browser_navigate,
        browser_get_page_info, browser_get_dom, browser_find_elements, browser_click,
        browser_fill, browser_submit, browser_scroll, browser_get_links,
        browser_get_forms, browser_get_cookies, browser_get_storage,
        browser_get_navigation_history, browser_get_network_events,
        browser_take_screenshot, browser_execute_script, browser_close_tab,
        browser_switch_tab.

        params_json is a JSON object string, for example {"session_id": "abc",
        "url": "http://127.0.0.1:8000/"}. Form submission and script execution need
        approvals_csv to include sensitive_browser_action and a valid approval token.
        """
        name = operation.strip()
        if name and not name.startswith("browser_"):
            name = f"browser_{name}"
        try:
            params = json.loads(params_json) if params_json.strip() else {}
        except json.JSONDecodeError as exc:
            return {"success": False, "error": f"params_json is not valid JSON: {exc}"}
        if not isinstance(params, dict):
            return {"success": False, "error": "params_json must encode an object"}
        approvals = [item.strip() for item in approvals_csv.split(",") if item.strip()]
        return client.browser_operation(
            name,
            params,
            target=target,
            approvals=approvals,
            approval_token=approval_token or None,
        )

    @mcp.tool()
    def get_security_run(run_id: str) -> Dict[str, Any]:
        """Fetch findings, tool history and notes for one run."""
        return client.get_run(run_id)

    @mcp.tool()
    def generate_security_report(run_id: str, fmt: str = "markdown") -> Dict[str, Any]:
        """Render the report for a run. fmt is markdown or json."""
        return client.get_report(run_id, fmt)


__all__ = ["register_platform_tools"]
