"""MCP server end-to-end test: FastMCP tools -> PlatformClient -> HTTP API."""

import asyncio
import json
import threading
from dataclasses import replace

from werkzeug.serving import make_server

from api.app import create_app
from core.bootstrap import build_platform
from mcp_layer.server import build_server

EXPECTED_TOOLS = {
    "hexstrike_health",
    "hexstrike_tools",
    "run_security_agent",
    "analyze_binary",
    "assess_web_target",
    "assess_api_target",
    "run_bug_bounty_workflow",
    "browser_control",
    "get_security_run",
    "generate_security_report",
}


def _tool_payload(result):
    if isinstance(result, tuple):
        result = result[0]
    if isinstance(result, dict):
        return result
    text = "".join(getattr(item, "text", "") for item in result)
    return json.loads(text)


def test_mcp_server_lists_and_calls_tools_against_live_api(settings, lab_server):
    live = replace(settings, data_dir=settings.data_dir.parent / "mcp-data")
    platform = build_platform(live)
    app = create_app(live, platform)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        mcp = build_server(base_url)
        tools = asyncio.run(mcp.list_tools())
        assert {tool.name for tool in tools} == EXPECTED_TOOLS

        health = _tool_payload(asyncio.run(mcp.call_tool("hexstrike_health", {})))
        assert health["status"] == "healthy"

        info = _tool_payload(asyncio.run(mcp.call_tool("hexstrike_tools", {})))
        assert any(tool["name"] == "nmap" for tool in info["tools"])

        run = _tool_payload(asyncio.run(mcp.call_tool(
            "run_security_agent",
            {"agent": "web_security", "target": f"{lab_server}/"},
        )))
        assert run["status"] == "completed", run
        assert run["new_findings"]

        fetched = _tool_payload(asyncio.run(mcp.call_tool(
            "get_security_run", {"run_id": run["run_id"]},
        )))
        assert fetched["run_id"] == run["run_id"]
    finally:
        server.shutdown()
        thread.join(timeout=5)
