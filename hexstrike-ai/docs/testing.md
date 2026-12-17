# Testing guide

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest
```

The suite uses only local fixtures and a local HTTP server. No external target
is contacted.

## Coverage

Unit tests:

- Scope policy: URL/host/CIDR parsing, local mode, allowlist, wildcard, deny
  precedence, scope documents.
- Registries, TTL cache and process manager (success, timeout, null byte).
- Parameter validation: required fields, choices, bounds, control characters,
  argument injection, unknown keys.
- Tool output parsers: nmap, nuclei JSONL, radare2 JSON stream, dedupe.
- Findings: evidence, confidence bounds, fingerprint stability, severity merge.
- Engine: scope rejection, missing tool skip, agent whitelist, approval gate,
  cache hits.
- Orchestrator: dependency order, failure propagation, cycle detection.
- JWT analysis, de Bruijn patterns, address packing, ROP assembly.
- Binary metadata on a real ELF (`/bin/true`), scripts and unknown data.
- Reporting: evidence rendering, artifacts, secret redaction.
- MCP tool registration and approval token passing with a fake client.
- Browser automation with a fake WebDriver: configuration validation, Firefox
  and GeckoDriver detection, compatibility policy, session isolation and
  cleanup, session limits and idle timeout, navigation policy (scheme, scope,
  redirect, timeout, failure), element selection, click, fill, submit, DOM
  extraction, screenshots, cookies redaction, storage, tabs, script blocking,
  crash recovery, network monitoring with and without BiDi, operation schema and
  parameter validation, approval gate, module recon/analyze evidence, agent
  modes and the missing dependency path.

Integration tests:

- API health, discovery, auth, invalid body, unknown agent, policy rejection.
- Browser operation listing, `browser_check` without a browser, and a clear
  error when an operation arrives without a session.
- Web agent against a local server: real CORS and header findings, report.
- Approval enforcement for active testing.
- Reverse engineering agent on `/bin/true` with real strings, objdump and r2.
- PoC artifact generation, JWT analysis, bug bounty scope and duplicates,
  report generation, rejected input.

## Test fixtures

`tests/fixtures/` holds nmap text, nuclei JSONL and radare2 JSON output. The
integration HTTP server lives in `tests/integration/conftest.py` and serves
headers, cookies, CORS reflection, `/admin`, `/robots.txt` and `/graphql`.

## What the tests do not cover

- Ghidra, pwntools, angr, binwalk and checksec runs: those tools are not
  installed in the test environment. Their adapters are covered by metadata and
  availability logic, not by a live run.
- Real nuclei scans and nmap scans against remote hosts.
- A live Firefox run: `tests/integration/test_browser_agent.py` skips every test
  that needs a real session when Firefox, GeckoDriver or Selenium is missing. On
  this machine Firefox and Selenium are present but GeckoDriver is not, so those
  five tests are skipped. The WebDriver BiDi handler path is therefore unverified
  here; the performance timeline fallback is covered by the fake driver.
- Browser behaviour for reflected input, so XSS is never claimed as validated.
- Performance and load.
