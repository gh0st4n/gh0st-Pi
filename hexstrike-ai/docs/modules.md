# Domain modules

Every module extends `modules.base.SecurityModule`, receives an
`ExecutionEngine`, enforces scope, and returns a `ModuleResult` with `data`,
`findings`, `errors` and `skipped_tools`. Findings always carry at least one
`Evidence` item. No module claims a vulnerability from a banner alone.

## reconnaissance

Methods: `passive(context, target, options)`, `active(context, target, options)`.

- Passive: DNS resolution, HTTP status and headers, page title, tech hints from
  headers, redirect chain, `robots.txt` disallow entries.
- Active: nmap on the requested port range. Needs a target inside the scope.
- Finding: server version disclosure (low) and an informational exposed services
  summary. Unreachable targets return `success=false` plus an error.

## reverse_engineering

Method: `analyze(context, binary, options)`.

- Parses ELF and PE metadata in pure Python: size, SHA-256, arch, bits, endian,
  entry point, PIE, RELRO and executable stack from program headers.
- Runs available tools from the registry: `strings`, `objdump`, `radare2`,
  `checksec`, `binwalk`, optionally `gdb` (`run_gdb=true` needs approval).
- Findings: executable stack (medium), non-PIE binary (low), missing RELRO
  (low), possible embedded secrets (low, confidence 0.35), function count (info).
- Writes the full analysis to `data/artifacts/<run>-<sha>-binary.json`.
- Ghidra (`GHIDRA_HOME`) and pwntools/angr adapters exist, but this module does
  not call them automatically: headless Ghidra is slow and its function export
  needs the shipped post script.

## vulnerability_research

Methods: `scan(context, target, options)`, `assess(context, options)`.

- `scan` runs nuclei if installed and needs approval. JSONL output becomes
  findings with template id, CVE and CWE evidence.
- `assess` deduplicates, classifies each finding by CWE into a weakness class
  with a root cause hint, builds a validation queue with the proof required, and
  correlates findings per target.
- CVE enrichment from an advisory feed is not implemented. The report says so.

## bug_bounty

Method: `run(context, target, options)`.

- Loads a scope document from `options.scope` or `options.scope_file`; the scope
  overrides platform policy for the run.
- Runs passive recon and web checks, and with `active=true` (approval) runs nmap
  and web path discovery.
- Detects duplicate findings against `data/known_findings.json` and lists the
  fingerprints already seen in earlier assessments.
- The MCP and API layers require a scope document for this agent.

## web_security

Method: `analyze(context, target, options)`.

Passive by default:
- Missing CSP, HSTS, `X-Content-Type-Options`, clickjacking protection and
  `Referrer-Policy`.
- Cookie flags: Secure, HttpOnly, SameSite.
- CORS: reflects a foreign Origin, especially with credentials (high).

With `active=true` and approval:
- Path discovery from `modules/web_security/wordlists/common.txt` (max 30
  paths, 0.2 s delay by default, configurable with `max_paths` and `delay`).
- Reflection probe with a unique marker (medium confidence, explicitly labelled
  as a signal, not as XSS proof).
- Single quote SQL error probe (medium confidence, labelled as a signal).

IDOR, business logic, file upload and SSTI are listed as manual checks. They are
not automated.

## browser_automation

Methods: `check`, `start`, `stop`, `recon(context, target, options)`,
`analyze(context, target, options)`, `interact(context, options)`, `close_all`,
plus `run_operation(context, operation, params)` for the 21 browser tools.

- Firefox only, driven by GeckoDriver through Selenium. See `docs/browser.md`.
- `recon`: page info, DOM summary, links, forms, inputs, meta tags, scripts,
  stylesheets, technology signals, `robots.txt` and `sitemap.xml`.
- `analyze`: security headers, cookie flags, session management, login form
  shape, form security, DOM sink indicators, CSP weaknesses, CORS behaviour,
  redirect parameters and an optional fragment reflection probe (needs
  `active_testing` approval).
- Findings: weak cookie attributes (low), login form over HTTP (medium),
  password sent with GET (medium), permissive CORS (medium/high), weak CSP (low),
  possible secret material (low), DOM sink indicator (info). Pattern based
  findings are labelled as indicators and stay unverified.
- Evidence: screenshot, DOM snapshot and a JSON evidence file in
  `data/artifacts/`.
- One shared `BrowserManager` serves every agent, with isolated profiles,
  `session.max_sessions`, idle sweep and shutdown cleanup.

## api_security

Method: `analyze(context, target, options)`.

- JWT analysis (`options.jwt`) works offline: rejects malformed tokens, flags
  `alg=none`, verifies HS256 against a small dictionary of weak secrets, checks
  `exp` presence and lifetime, and flags dangerous `kid` values.
- OpenAPI discovery (`/openapi.json`, `/swagger.json`, `/v3/api-docs`,
  `/api-docs`, `/swagger/v1/swagger.json`): counts paths, lists security
  schemes, finds operations without a security requirement.
- GraphQL introspection: reports enabled introspection at the URL or `/graphql`.
- Rate limit check with `rate_limit=true` and approval: sends up to 25 rapid
  requests and reports when no 429 is observed.

## exploit_research

Methods: `analyze(context, binary, options)`, `generate_poc(context, finding, ...)`.

- `cyclic`, `find_offset`, `pack_address`, `build_rop_chain` and
  `parse_gadget_lines` are pure functions with unit tests.
- `generate_poc` writes a pwntools skeleton to `data/artifacts/`. The skeleton is
  marked NOT EXECUTED and uses a placeholder offset.
- No module executes a generated exploit. GDB execution is the only tool that
  runs a target binary, and it needs `exploit_execution` approval.
