# Migration guide

## What changed

- New modular platform: `config/`, `core/`, `api/`, `mcp_layer/`, `modules/`,
  `agents/`, `integrations/`, `services/`, `tests/`, `docs/`.
- New entrypoints: `python3 -m api.app` and `python3 hexstrike_mcp_modular.py`.
- FastMCP interface with nine platform tools.
- Central scope policy and an approval gate for active and risky actions.
- Tool execution without a shell, with timeouts, output caps, caching and
  structured results.
- Domain modules for reconnaissance, reverse engineering, vulnerability research,
  bug bounty, web security, API security and exploit research.
- Eight specialized agents with a shared analysis context.

## What did not change

- `hexstrike_server.py` and its Flask routes.
- `hexstrike_mcp.py` and its MCP tools.
- `hexstrike-ai-mcp.json`.
- `requirements.txt` keeps all original dependencies; new ones are added below
  the original block.

The legacy scripts are not imported by the new platform. Nothing in the new tree
edits or removes their behaviour, so existing clients keep working.

## Why a separate platform

The audit found that both legacy files are monolithic (about 17k and 5k lines),
mix HTTP routes, business logic and tool execution, and duplicate tool metadata.
Refactoring them in place would have changed 150+ routes and every MCP tool in
one step, with a high risk of regression. The new platform is additive, so it
can be validated on its own and adopted endpoint by endpoint.

## Mapping legacy to modular

| Legacy endpoint | Modular equivalent |
| --- | --- |
| `POST /api/tools/nmap` | `POST /api/platform/agents/recon/run` with `{"target": ..., "options": {"active": true}}` |
| `POST /api/tools/nuclei` | `POST /api/platform/agents/vulnerability_research/run` |
| `POST /api/intelligence/analyze-target` | `GET /api/platform/modules/reconnaissance` metadata plus recon agent |
| `POST /api/bugbounty/*` | `POST /api/platform/agents/bug_bounty/run` with a scope document |
| `POST /api/tools/gdb`, `radare2`, `checksec`, `strings`, `objdump` | `POST /api/platform/agents/reverse_engineering/run` |
| `POST /api/tools/api_fuzzer`, `jwt_analyzer`, `graphql_scanner` | `POST /api/platform/agents/api_security/run` |
| `GET /health` | `GET /health` (modular app) and `GET /api/platform/health` |
| `POST /api/command` | Not provided. Arbitrary shell execution is intentionally absent from the new API. |

## Adopting the new platform

1. Install dependencies in a virtual environment.
2. Set `HEXSTRIKE_API_TOKEN` and `HEXSTRIKE_APPROVAL_TOKEN`.
3. Choose scope: `HEXSTRIKE_SCOPE_MODE=local` for lab work, or a scope file for
   an authorized program.
4. Start `python3 -m api.app` and check `GET /health`.
5. Point a test client or the modular MCP server at the new API.
6. Keep the legacy server running for old clients until they move.

## Known gaps

- No CVE advisory feed integration. Findings carry CVE ids from templates only.
- No authenticated crawling, OpenAPI fuzzing or GraphQL query fuzzing.
- IDOR, business logic, file upload and SSTI need manual testing; the API returns
  a manual checklist.
- No exploit execution. PoC generation writes a reviewed skeleton only.
- Runs are stored in memory, so they do not survive a restart.
