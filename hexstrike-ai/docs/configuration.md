# Configuration

All runtime configuration comes from environment variables and YAML files in
`config/`. Source code does not hardcode ports, paths or timeouts.

## Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `HEXSTRIKE_HOST` | `127.0.0.1` | API bind address |
| `HEXSTRIKE_PORT` | `8888` | API port |
| `HEXSTRIKE_API_TOKEN` | unset | When set, every API call except `/health` needs `Authorization: Bearer <token>` |
| `HEXSTRIKE_SCOPE_MODE` | `local` | `local` (private/loopback only), `allowlist`, or `open` |
| `HEXSTRIKE_ALLOWED_TARGETS` | empty | Comma separated hosts, CIDRs or `*.domain` patterns |
| `HEXSTRIKE_SCOPE_FILE` | unset | YAML or JSON scope document |
| `HEXSTRIKE_DATA_DIR` | `./data` | Run artifacts and the duplicate finding index |
| `HEXSTRIKE_CONFIG_DIR` | `./config` | Directory for `tools.yaml`, `agents.yaml` and `browser.yaml` |
| `HEXSTRIKE_BROWSER_CONFIG` | unset | Alternative browser configuration file (default `config/browser.yaml`) |
| `HEXSTRIKE_CACHE_ENABLED` | `true` | Tool result cache |
| `HEXSTRIKE_CACHE_TTL` | `900` | Cache entry lifetime in seconds |
| `HEXSTRIKE_CACHE_MAX_ENTRIES` | `512` | Cache size limit |
| `HEXSTRIKE_TOOL_TIMEOUT` | `300` | Default tool timeout in seconds |
| `HEXSTRIKE_MAX_OUTPUT_BYTES` | `1000000` | Captured output limit per stream |
| `HEXSTRIKE_REQUIRE_APPROVAL` | `true` | Require the approval gate for active and risky actions |
| `HEXSTRIKE_APPROVAL_TOKEN` | unset | Human approval token |
| `HEXSTRIKE_LOG_LEVEL` | `INFO` | Log level |
| `HEXSTRIKE_LOG_JSON` | `true` | JSON lines logging |
| `HEXSTRIKE_LOG_FILE` | unset | Optional log file |
| `GHIDRA_HOME` | unset | Ghidra install directory (`support/analyzeHeadless`) |
| `HEXSTRIKE_SERVER_URL` | `http://127.0.0.1:8888` | Base URL used by the MCP client |

Secrets are redacted from logs and reports. The redaction list is
`HEXSTRIKE_API_TOKEN`, `HEXSTRIKE_APPROVAL_TOKEN`, `HEXSTRIKE_TOOL_TOKEN`,
`AWS_SECRET_ACCESS_KEY`, `GITHUB_TOKEN` and `OPENAI_API_KEY`.

## Scope policy

- `local` (default): loopback, private, link local and `.local` hosts only.
- `allowlist`: only hosts that match `HEXSTRIKE_ALLOWED_TARGETS` or the scope file.
- `open`: no restriction. Use only on systems you own.
- A scope document with entries is authoritative: a target must match an
  `in_scope` entry and must not match an `out_of_scope` entry.

```yaml
# scope.yaml
in_scope:
  - "*.example.com"
  - 10.10.0.0/16
out_of_scope:
  - admin.example.com
```

## tools.yaml

The registry reads `config/tools.yaml`. It owns discovery, risk, timeout,
approval behaviour and the parameter list that the API accepts. Code adapters
own argv construction and output parsing. If YAML declares a parameter that the
adapter does not define, startup fails with `ConfigurationError`.

YAML entries without an adapter are skipped with a warning, so a tool can be
described before its adapter exists.

## agents.yaml

`config/agents.yaml` can disable an agent, change its description, or narrow its
tool whitelist. Unknown agent names are logged and ignored.

## browser.yaml

`config/browser.yaml` holds the browser automation settings: Firefox binary,
GeckoDriver path, Selenium timeouts, session limits, network monitoring and the
browser safety switches. Every key is validated at load time and an unknown key
stops the load with a message. `engine` must be `firefox`; `chrome`, `chromium`
and similar values are rejected.

See `docs/browser.md` for the full key table and the installation steps.

## Approval

Active tests, exploit execution, high risk tools and sensitive browser steps
need an approval token when `HEXSTRIKE_REQUIRE_APPROVAL=true`. Pass it as
`X-Approval-Token`, `approval_token` in the body, or
`HEXSTRIKE_APPROVAL_TOKEN` for MCP. Requested actions are `active_testing`,
`exploit_execution`, `destructive_tool` and `sensitive_browser_action`
(browser form submission and script execution).

If approval is required but no token is configured, the platform denies the
action instead of running it.
