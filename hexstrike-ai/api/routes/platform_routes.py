"""Platform API routes. Thin HTTP layer over modules and agents."""

from __future__ import annotations

from typing import Any, Dict

from flask import Blueprint, current_app, jsonify, request

from api.middleware.errors import token_from_request
from api.schemas.requests import (
    parse_approvals,
    parse_json_object,
    parse_module_path,
    parse_options,
    parse_run_request,
    parse_target,
)
from core.exceptions import ValidationError

platform_bp = Blueprint("platform", __name__, url_prefix="/api/platform")


def get_platform():
    return current_app.extensions["hexstrike"]


@platform_bp.get("/health")
def platform_health():
    return jsonify(get_platform().health())


@platform_bp.get("/info")
def platform_info():
    platform = get_platform()
    return jsonify(
        {
            "modules": [module.metadata() for module in platform.modules],
            "agents": [agent.metadata() for agent in platform.agents.values()],
            "tools": platform.engine.available_tools(),
        }
    )


@platform_bp.get("/tools")
def list_tools():
    return jsonify({"tools": get_platform().engine.available_tools()})


@platform_bp.get("/agents")
def list_agents():
    return jsonify({"agents": [agent.metadata() for agent in get_platform().agents.values()]})


@platform_bp.get("/modules")
def list_modules():
    return jsonify({"modules": [module.metadata() for module in get_platform().modules]})


@platform_bp.get("/browser")
def list_browser_operations():
    platform = get_platform()
    module = platform.modules.find("browser_automation")
    if module is None:
        raise ValidationError("The browser_automation module is not registered")
    return jsonify(
        {
            "engine": "firefox",
            "webdriver": "geckodriver",
            "framework": "selenium",
            "available": module.manager.available(),
            "operations": module.tools.schemas(),
            "diagnostics": module.manager.diagnostics(),
        }
    )


@platform_bp.post("/browser/<operation>")
def run_browser_operation(operation: str):
    """Run one validated browser operation, for example browser_start."""
    platform = get_platform()
    module = platform.modules.find("browser_automation")
    if module is None:
        raise ValidationError("The browser_automation module is not registered")
    payload = parse_json_object(request.get_json(silent=True))
    params = payload.get("params") or {}
    if not isinstance(params, dict):
        raise ValidationError("'params' must be a JSON object")
    options = parse_options(payload.get("options"))
    approvals = parse_approvals(payload.get("approvals"))
    if approvals:
        options["approvals"] = list(approvals)
    token = payload.get("approval_token") or request.headers.get("X-Approval-Token") or None
    if token is not None and not isinstance(token, str):
        raise ValidationError("'approval_token' must be a string")
    target = parse_target(payload.get("target"))
    context = platform.create_context(target, options=options, approval_token=token)
    result = module.run_operation(context, operation, params)
    platform.runs.save(context)
    return jsonify({"run_id": context.run_id, **result})


@platform_bp.post("/agents/<agent_name>/run")
def run_agent(agent_name: str):
    platform = get_platform()
    payload = parse_json_object(request.get_json(silent=True))
    parsed = parse_run_request(payload)
    token = parsed["approval_token"] or request.headers.get("X-Approval-Token") or None
    context, result = platform.run_agent(
        agent_name,
        parsed["target"],
        options=parsed["options"],
        approval_token=token,
    )
    return jsonify(
        {
            "run_id": context.run_id,
            "agent": result.agent,
            "status": result.status,
            "confidence": round(result.confidence, 2),
            "findings_total": result.findings_total,
            "new_findings": [finding.to_dict() for finding in result.new_findings],
            "data": result.data,
            "errors": result.errors,
            "next_actions": result.next_actions,
            "duration": round(result.duration, 3),
        }
    )


@platform_bp.post("/modules/<module_name>/<method_name>")
def run_module(module_name: str, method_name: str):
    platform = get_platform()
    name = parse_module_path(module_name)
    method = parse_module_path(method_name)
    payload = parse_json_object(request.get_json(silent=True))
    parsed = parse_run_request(payload)
    if name not in platform.modules:
        raise ValidationError(f"Unknown module: {name}", details={"available": platform.modules.names()})
    token = parsed["approval_token"] or request.headers.get("X-Approval-Token") or None
    pass_target = method in ("analyze", "scan", "run", "passive", "active", "recon")
    if pass_target and not parsed["target"]:
        raise ValidationError(f"Method '{method}' needs a target")
    context, result = platform.run_module(
        name,
        method,
        parsed["target"],
        options=parsed["options"],
        approval_token=token,
        pass_target=pass_target,
    )
    return jsonify({"run_id": context.run_id, "result": result.to_dict()})


@platform_bp.get("/runs")
def list_runs():
    return jsonify({"runs": get_platform().runs.summaries()})


@platform_bp.get("/runs/<run_id>")
def get_run(run_id: str):
    context = get_platform().runs.get(run_id)
    if context is None:
        from core.exceptions import LookupError_

        raise LookupError_(f"Run not found: {run_id}")
    return jsonify(context.summary())


@platform_bp.get("/runs/<run_id>/report")
def get_report(run_id: str):
    platform = get_platform()
    context = platform.runs.get(run_id)
    if context is None:
        from core.exceptions import LookupError_

        raise LookupError_(f"Run not found: {run_id}")
    fmt = (request.args.get("format") or "markdown").lower()
    if fmt == "json":
        return jsonify(platform.reporter.to_json(context))
    return current_app.response_class(platform.reporter.to_markdown(context), mimetype="text/markdown")
