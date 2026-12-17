# MCP integration

The MCP layer is a thin client of the platform API. It holds no business logic
and no tool code.

## Start

```bash
# 1) platform API
python3 -m api.app --port 8888

# 2) MCP server (stdio)
python3 hexstrike_mcp_modular.py --server http://127.0.0.1:8888
```

Client configuration:

```json
{
  "mcpServers": {
    "hexstrike-ai-modular": {
      "command": "python3",
      "args": ["/path/to/hexstrike-ai/hexstrike_mcp_modular.py",
               "--server", "http://127.0.0.1:8888"],
      "env": {
        "HEXSTRIKE_API_TOKEN": "optional-api-token",
        "HEXSTRIKE_APPROVAL_TOKEN": "optional-approval-token"
      },
      "timeout": 600,
      "alwaysAllow": []
    }
  }
}
```

`hexstrike_mcp.py` and `hexstrike-ai-mcp.json` remain the v6 entrypoints and keep
working unchanged.

## Tools

| Tool | Calls |
| --- | --- |
| `hexstrike_health` | GET `/health` |
| `hexstrike_tools` | GET `/api/platform/info` |
| `run_security_agent` | POST agent run, `options_json` is a JSON object string |
| `analyze_binary` | reverse engineering agent, optional approved GDB |
| `assess_web_target` | web agent, optional approved active checks |
| `assess_api_target` | API agent with optional JWT and rate limit check |
| `run_bug_bounty_workflow` | bug bounty agent, scope JSON is required |
| `browser_control` | POST one browser operation, `params_json` is a JSON object string |
| `get_security_run` | GET run findings |
| `generate_security_report` | GET report in markdown or JSON |

Every tool returns the API response dictionary. Errors are returned as
`{"success": false, "error": "..."}` with the HTTP status when available. The
ten tools are verified to register with the installed `mcp` SDK.

## Browser tools

`browser_control` takes an operation name, a JSON parameter string, an optional
target and an optional approval list:

```text
browser_control(operation="browser_check")
browser_control(operation="browser_start", target="http://127.0.0.1:8000/",
                params_json="{\"headless\": true}")
browser_control(operation="browser_get_links", params_json="{\"session_id\": \"<id>\"}")
browser_control(operation="browser_stop", params_json="{\"session_id\": \"<id>\"}")
```

Form submission and script execution need `approvals_csv` to contain
`sensitive_browser_action` plus a valid approval token. The 21 operations and
their parameters are listed by GET `/api/platform/browser` and in
`docs/browser.md`.

## Approval

Set `HEXSTRIKE_APPROVAL_TOKEN` or pass `approval_token` to a tool. The platform
still enforces its own policy; a token only unlocks actions that policy marks as
sensitive.

## Dependencies

The `mcp` package is optional. Without it, the API and all modules still work;
only the MCP server refuses to start, with a clear message.
