# API reference

Base URL: `http://127.0.0.1:8888`. Start it with `python3 -m api.app`.

Authentication: when `HEXSTRIKE_API_TOKEN` is set, send
`Authorization: Bearer <token>`. `/health` stays public.

## Health and discovery

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Status, available tool count, agents, cache |
| GET | `/api/platform/health` | Detailed platform health and recent runs |
| GET | `/api/platform/info` | Modules, agents and tools with metadata |
| GET | `/api/platform/tools` | Tool availability, risk, parameters |
| GET | `/api/platform/agents` | Agent list and whitelists |
| GET | `/api/platform/modules` | Module list and required tools |
| GET | `/api/platform/browser` | Browser diagnostics and the 21 operations with schemas |

## Run an agent

`POST /api/platform/agents/<agent>/run`

```json
{
  "target": "http://127.0.0.1:8080",
  "options": {"active": true, "max_paths": 20},
  "approvals": ["active_testing"]
}
```

Send the approval token in `X-Approval-Token` or `approval_token`. With
`active: true`, the `active_testing` approval is implied; you do not have to
list it in `approvals`.

Response contains `run_id`, `agent`, `status`, `confidence`, `new_findings`,
`data`, `errors`, `next_actions` and `duration`.

Agent options:

| Agent | Options |
| --- | --- |
| `recon` | `active`, `ports`, `scan_type`, `timeout` |
| `reverse_engineering` | `binary` (or target), `run_gdb`, `analysis_level` |
| `vulnerability_research` | `severity`, `tags`, `templates`, `scan` |
| `bug_bounty` | `scope` or `scope_file`, `active`, `timeout` |
| `web_security` | `active`, `max_paths`, `delay`, `timeout` |
| `api_security` | `jwt`, `rate_limit`, `requests`, `timeout`, `browser` |
| `browser` | `mode`, `steps`, `login`, `keep_session`, `screenshot`, `session_id` |
| `exploit_research` | `finding_id`, `binary`, `offset`, `generate_poc` |
| `report` | `format`: `markdown` or `json` |

## Run one module method

`POST /api/platform/modules/<module>/<method>`

Examples:

```json
{"target": "http://127.0.0.1:8080/"}
```

```json
{"target": "http://127.0.0.1:8080", "options": {"active": true}}
```

`analyze`, `scan`, `run`, `passive` and `active` take a target.
`POST /api/platform/modules/vulnerability_research/assess` takes no target and
works on the new run only, so use the agent when you want correlation with
earlier findings.

## Browser operations

`POST /api/platform/browser/<operation>`

```json
{
  "target": "http://127.0.0.1:8000/",
  "params": {"session_id": "9f2c1a7c0b44", "url": "http://127.0.0.1:8000/admin"},
  "approvals": ["sensitive_browser_action"]
}
```

Operation names are `browser_check`, `browser_start`, `browser_stop`,
`browser_navigate`, `browser_get_page_info`, `browser_get_dom`,
`browser_find_elements`, `browser_click`, `browser_fill`, `browser_submit`,
`browser_scroll`, `browser_get_links`, `browser_get_forms`,
`browser_get_cookies`, `browser_get_storage`,
`browser_get_navigation_history`, `browser_get_network_events`,
`browser_take_screenshot`, `browser_execute_script`, `browser_close_tab` and
`browser_switch_tab`. Each one has a declared input schema, validated
parameters, session validation and a structured result with `status` of `ok`,
`rejected`, `blocked`, `needs_approval` or `error`. Policy failures are returned
inside the body, not as an HTTP error.

Browser automation needs Firefox and GeckoDriver. Without them `browser_check`
still answers with diagnostics. See `docs/browser.md`.

## Runs and reports

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/platform/runs` | Stored run summaries |
| GET | `/api/platform/runs/<run_id>` | Findings, evidence, tools, notes |
| GET | `/api/platform/runs/<run_id>/report?format=markdown` | Report text |
| GET | `/api/platform/runs/<run_id>/report?format=json` | Report object |

Runs live in memory for six hours, with at most 200 entries. Reports are also
written to `data/artifacts/`.

## Errors

| Status | Cause |
| --- | --- |
| 400 | Invalid body, unknown parameter, bad approval action |
| 401 | Missing or wrong API token |
| 403 | Target outside scope, or approval required |
| 404 | Unknown agent, module, run or tool |
| 503 | Tool not installed |
| 500 | Unhandled server error |

Error bodies: `{"error": "...", "type": "...", "details": {...}}`. Secrets are
redacted. Command execution keys (`command`, `shell`, `cmd`, `argv`) are refused
in `options`.

An agent catches policy errors and returns HTTP 200 with `status: "rejected"`
(scope) or `status: "needs_approval"` (approval) plus `errors`. A direct module
call raises instead, so it returns 403 for scope and approval failures.

## Example

```bash
curl -s -X POST http://127.0.0.1:8888/api/platform/agents/web_security/run \
  -H 'Content-Type: application/json' \
  -d '{"target":"http://127.0.0.1:8080/"}'
```
