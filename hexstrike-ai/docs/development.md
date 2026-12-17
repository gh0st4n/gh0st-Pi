# Development guide

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest
.venv/bin/python -m api.app
```

Some distributions mark the system Python as externally managed. Use the
virtual environment; do not pass `--break-system-packages`.

## Conventions

- Python 3.9+ syntax, full type hints on public functions and classes.
- One responsibility per file. No file above roughly 500 lines.
- Business logic lives in `modules/`; interfaces stay thin.
- Imports point downward: `api`/`mcp_layer` -> `agents` -> `modules` ->
  `core`/`integrations`/`services` -> `config`.
- No hardcoded paths, ports, tokens or binaries.
- Every finding needs evidence and a confidence value.
- Exceptions come from `core.exceptions`; interfaces map them to HTTP codes.
- Logging is structured (`logger.info("event", extra={...})`), never with
  secrets.

## Add a module

1. Create `modules/<domain>/module.py` with a `SecurityModule` subclass.
2. Set `name`, `description` and `requires_tools`.
3. Implement a public method that takes `(context, target, options)` or
   `(context, options)` and returns `ModuleResult`.
4. Validate scope with `self.enforce_scope`.
5. Use `self.run_tool`, which returns `None` for missing tools.
6. Emit `Finding` objects with `Evidence`.
7. Register the module in `core/bootstrap.py:build_platform`.
8. Add unit tests and, if it makes network calls, a local server integration
   test.

## Add an agent

1. Subclass `BaseAgent` in `agents/`.
2. Set `name`, `domain`, `module_names` and the minimum `allowed_tools`.
3. Implement `execute` and return a dict. Keys: `status`, `module_result`,
   `errors`, `next_actions`.
4. Raise `ValidationError` for missing input and `ApprovalRequired` only through
   the approval gate.
5. Register the class in `agents/loader.py` and describe it in
   `config/agents.yaml`.
6. Add an integration test.

## Interface changes

- API routes live in `api/routes/`; validate input with `api/schemas/`.
- MCP tools live in `mcp_layer/tools/`; they call `PlatformClient` only.
- Never duplicate module logic in a route or an MCP tool.

## Checks before a change is done

```bash
.venv/bin/python -m pytest
.venv/bin/python -m compileall -q config core api agents modules integrations services mcp_layer
```

Report only what the checks showed. Tool runs that need Ghidra, angr, pwntools,
binwalk or checksec cannot pass in an environment where those are missing.
