# Architecture

The platform is a layered, modular system. Each layer has one job and depends
only on the layer below it.

```text
API (Flask)      MCP (FastMCP)           <- interfaces
        \        /
         agents/                        <- workflows and shared context
            |
         modules/                       <- domain business logic
            |
   core/ (engine, registry, policy)     <- execution, scope, approval
            |
 integrations/  services/               <- tool adapters, process, cache, logs
            |
         config/                        <- settings and YAML metadata
```

## Layer rules

- `integrations/` builds argv lists and parses tool output. It never knows about
  Flask, MCP or agents.
- `modules/` contains domain logic. It calls tools through `ExecutionEngine` and
  returns `ModuleResult` with evidence based `Finding` objects.
- `agents/` coordinates modules through one shared `AnalysisContext`. Agents do
  not run tools directly.
- `api/` and `mcp_layer/` are thin interfaces. They parse input, call an agent or
  module, and serialize the result.
- `core/` holds cross cutting policy: tool registry, scope checks, approval gate,
  orchestration and the platform container.
- `services/` holds reusable infrastructure: process execution, cache, logging,
  reporting, run storage.

Dependency direction is one way. Lower layers never import upper layers.

## Directory map

```text
config/          settings.py, tools.yaml, agents.yaml, scope.yaml
core/            engine.py, registry.py, orchestrator.py, context.py, scope.py,
                 approval.py, lifecycle.py, bootstrap.py, exceptions.py
api/             app.py, routes/, middleware/, schemas/
mcp_layer/       server.py, client.py, tools/  (MCP interface)
modules/         reconnaissance/, reverse_engineering/, vulnerability_research/,
                 bug_bounty/, web_security/, api_security/, exploit_research/,
                 browser_automation/
agents/          base.py and one file per specialized agent (incl. browser_agent.py)
integrations/    base.py, loader.py, nmap/, nuclei/, radare2/, ghidra/, gdb/,
                 pwntools/, binutils/, symbolic/, browser/ (firefox, geckodriver,
                 selenium)
services/        cache.py, process_manager.py, logging.py, reporting.py,
                 result_processor.py, run_store.py
tests/           unit/, integration/, fixtures/
docs/            architecture, configuration, modules, agents, api, mcp,
                 tool-integration, testing, migration, development
```

## Why `mcp_layer/` instead of `mcp/`

The suggested tree used a local package named `mcp`. That name shadows the
official `mcp` SDK, so `from mcp.server.fastmcp import FastMCP` resolved to the
local folder and failed. The audit found this conflict, so the interface package
is named `mcp_layer`. The root launcher `hexstrike_mcp_modular.py` keeps the
start command short.

## Browser layer

`integrations/browser/` creates the Firefox WebDriver and detects the binaries.
`modules/browser_automation/` owns sessions, analysis and evidence, and never
builds a WebDriver itself. One `BrowserManager` is shared by every agent, so the
platform does not start a Firefox per agent. `config/browser.yaml` holds the
settings. Details: `docs/browser.md`.

## Legacy compatibility

`hexstrike_server.py` and `hexstrike_mcp.py` are unchanged. They keep serving
their original Flask routes and MCP tools. The modular platform runs beside them
and does not import them. To use both at the same time, run them on different
ports (`HEXSTRIKE_PORT` and `--port`).

## Data flow of one run

1. The API validates the request and creates an `AnalysisContext`.
2. `Platform.create_context` validates the approval token when active testing is
   requested.
3. The agent selects its whitelisted tools and its domain module.
4. The module validates the target with the scope enforcer.
5. `ExecutionEngine` checks availability, validates parameters, runs the process
   without a shell, enforces timeout, parses output and records the result.
6. Findings go into the shared context with evidence and confidence.
7. The run is stored in memory. Reports are written to `data/artifacts/`.
