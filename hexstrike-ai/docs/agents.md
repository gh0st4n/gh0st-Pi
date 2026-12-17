# AI agents

Agents coordinate domain modules with one shared `AnalysisContext`. They do not
run tools, and they cannot use a tool outside their whitelist.

| Agent | Modules | Tools | Purpose |
| --- | --- | --- | --- |
| `recon` | reconnaissance | nmap, subfinder | Passive fingerprint, passive subdomains, approved port discovery |
| `reverse_engineering` | reverse_engineering | strings, objdump, radare2, ghidra, gdb, pwntools, angr, binwalk, checksec | Binary metadata, strings, functions, protections |
| `vulnerability_research` | vulnerability_research | nuclei | Template scan and evidence classification |
| `bug_bounty` | bug_bounty | nmap | Scope driven workflow with duplicate detection |
| `web_security` | web_security | ffuf | Headers, CORS, cookies, approved active probes and ffuf discovery |
| `api_security` | api_security | none | OpenAPI, GraphQL and JWT analysis |
| `browser` | browser_automation | none | Firefox recon, interaction, client-side analysis, evidence |
| `exploit_research` | exploit_research | pwntools, checksec, gdb, radare2 | Offsets, ROP assembly, PoC skeletons |
| `report` | none | none | Markdown and JSON report |

## Browser agent

`BrowserAgent` owns the Firefox workflow: validate scope, check Firefox and
GeckoDriver, open one isolated session, navigate, interact, collect evidence,
analyse, hand findings to the other agents and close the session.

Modes: `recon`, `security` (default), `auth`, `interaction`, `full`. Options:
`target`, `mode`, `steps` (list of `{action, ...}`), `login` (`username`,
`password`, selectors), `keep_session`, `screenshot`.

Other agents use the same shared browser service with `{"browser": true}`:
`recon` (pages, links, forms, endpoints, technology), `web_security` (client-side
checks), `api_security` (endpoints the frontend calls), `bug_bounty` (browser
recon inside the program scope). No agent builds a second Firefox on its own.

Extra options:

- `recon`: `{"subdomains": true}` runs passive subdomain discovery through the
  shared `subfinder` adapter and records findings with evidence.
- `web_security`: `{"active": true, "ffuf": true}` (with approval) runs path
  discovery through the shared `ffuf` adapter and records matches with evidence.
- Any agent: `{"ai": true}` asks the shared gh0st-Pi Task Router for an analysis
  of the run. `{"ai": {"local_only": true}}` sends model `gh0st-local`.

## Shared routing

Agents never implement their own routing. `services/shared_router.py` is a thin
client to the local `gh0st-router` OpenAI-compatible endpoint
(`GH0ST_ROUTER_ENDPOINT`, default `http://127.0.0.1:8090/v1`).

- The request carries `model` (`gh0st-auto` or `gh0st-local`), the agent's
  router `category` and the run summary as evidence.
- Tier choice, local priority, same-tier fallback, local-only and the
  sensitive-data guard stay in the shared Task Router.
- Endpoints outside localhost are rejected unless `GH0ST_ALLOW_REMOTE_ROUTER=1`.
- When the router is unavailable or rejects the request, the agent still
  returns `status="completed"`; `data.ai_analysis` has `available: false` and an
  error message, and the context records a note.
- `ai` is off by default; normal agent runs make no router request.

## Shared context

One context per run holds:

- `findings`: deduplicated by fingerprint. A duplicate keeps the higher severity,
  the higher confidence and all evidence.
- `tool_records`: tool, success, duration, cache state and error.
- `module_results`: every module result for the run.
- `artifacts`: files written under `data/artifacts/`.
- `notes`: skipped tools and policy notes.
- `approval`: the granted action set for this run.

Later agents reuse earlier results. The vulnerability agent classifies findings
that the web or bug bounty agent produced, and the report agent renders the same
context.

## Confidence and evidence

- A finding without evidence is not created by any module.
- An agent reports `confidence` as the mean confidence of its new findings.
- Automated signals stay `unverified`. Only a human marks a finding `validated`.
- The vulnerability module caps confidence from tool output at 0.75 and marks
  reflection and SQL error signals at 0.45 and 0.40.

## Orchestration

`core.orchestrator.Orchestrator` runs `Task` objects in dependency order. A
failed task skips its dependents and is recorded as `skipped`. Circular
dependencies are rejected. Agents can compose module calls directly; the
orchestrator is available for custom multi-step plans.

## Tool relevance

- An agent sets the context tool whitelist on its first run.
- The engine raises `ToolNotPermitted` for anything else.
- Modules use `engine.try_tool`, so a missing tool is recorded as skipped and the
  workflow continues.

## Human approval

Active testing and exploit execution need `active_testing` or
`exploit_execution` approval. The API and MCP layers pass the token to
`Platform.create_context`. An agent that is denied returns
`status="needs_approval"` with the reason.
