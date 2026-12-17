# Browser automation (Firefox)

The browser automation module gives every agent one shared Firefox engine. It
drives Firefox through GeckoDriver with Selenium WebDriver.

Stack: **Firefox + GeckoDriver + Selenium**. Chrome, Chromium and ChromeDriver
are not supported and `config/browser.yaml` rejects them at load time.

## Where the code lives

```text
integrations/browser/          engine layer: no security logic, no agents
  firefox.py                   executable discovery and `--version` parsing
  geckodriver.py               executable discovery, version, compatibility policy
  selenium.py                  WebDriver factory, profile isolation, cleanup
modules/browser_automation/    domain layer: no WebDriver setup
  manager.py                   BrowserManager: detection, sessions, limits, cleanup
  session.py                   BrowserSession: navigation, tabs, cookies, storage
  controller.py                BrowserController: selectors, clicks, forms, scripts
  inspector.py                 BrowserInspector: DOM, links, forms, technologies
  network_monitor.py           BrowserNetworkMonitor: requests and resource loads
  security_analyzer.py         BrowserSecurityAnalyzer: client-side checks
  schemas.py                   validators and the input schema of every operation
  tools.py                     BrowserToolset: the 21 validated operations
  module.py                    BrowserAutomationModule: workflows and evidence
  exceptions.py                error types
agents/browser_agent.py        BrowserAgent: the workflow an AI client calls
config/browser.yaml            validated configuration
```

The engine layer knows nothing about findings. The module layer never builds a
WebDriver by hand: it asks `BrowserManager`.

## Installation (Linux)

```bash
# Firefox (either package is accepted)
sudo apt install firefox-esr      # Debian/Ubuntu
sudo dnf install firefox          # Fedora

# Selenium
.venv/bin/pip install 'selenium>=4.15,<5'

# GeckoDriver: install it yourself, the platform does not download binaries
# 1) pick the release that matches your Firefox version:
#    https://github.com/mozilla/geckodriver/releases
# 2) place the binary somewhere on PATH or set the path in config/browser.yaml
sudo install -m 0755 geckodriver /usr/local/bin/geckodriver

# verify
firefox --version
geckodriver --version
```

A custom location works without PATH changes:

```yaml
browser:
  firefox:
    binary_path: /opt/firefox/firefox
  geckodriver:
    path: /opt/geckodriver/geckodriver
```

Check what the platform sees:

```bash
curl -s http://127.0.0.1:8888/api/platform/browser | python3 -m json.tool
```

The `diagnostics` block reports the Firefox path and version, the GeckoDriver
path and version, the Selenium version, and a compatibility status of `ok`,
`warn`, `unsupported` or `unknown`. When a dependency is missing, browser
operations fail with a clear message and the rest of HexStrike AI keeps running.

### Automatic download

`geckodriver.auto_download` is `false` by default. While it is false, Selenium
Manager is blocked (`SE_OFFLINE=true`) and a missing driver is a hard error. Set
it to `true` only when you accept that Selenium Manager fetches a driver binary.

## Configuration

`config/browser.yaml` is loaded by `config.get_browser_config(settings)`, cached,
and validated key by key. Unknown keys fail at load time. Set
`HEXSTRIKE_BROWSER_CONFIG` to use a different file.

| Key | Default | Meaning |
| --- | --- | --- |
| `engine` | `firefox` | Only `firefox` is accepted |
| `firefox.binary_path` | `auto` | `auto`, a path, or a name on PATH |
| `firefox.headless` | `true` | Headless session; override per call |
| `firefox.private_mode` | `true` | Private browsing preferences |
| `firefox.window_size` | `1280x900` | Window size |
| `firefox.user_agent` | `HexStrike-BrowserAgent/7.0 ...` | Request user agent |
| `geckodriver.path` | `auto` | `auto`, a path, or a name on PATH |
| `geckodriver.auto_download` | `false` | Explicit consent for Selenium Manager |
| `geckodriver.log_level` | `warn` | `off`, `warn`, `info`, `debug` |
| `selenium.page_load_timeout` | `30` | Seconds per page load |
| `selenium.script_timeout` | `30` | Seconds per script |
| `selenium.implicit_wait` | `0` | Seconds; 0 is deliberate |
| `session.isolated_profiles` | `true` | One temporary profile per session |
| `session.max_sessions` | `3` | Concurrent sessions (1-10) |
| `session.cleanup_on_exit` | `true` | Close sessions at platform shutdown |
| `session.idle_timeout` | `900` | Seconds before an idle session is closed |
| `session.profile_root` | empty | Empty means `<data_dir>/browser_profiles` |
| `network.monitoring` | `true` | Collect request and resource data |
| `network.use_webdriver_bidi` | `auto` | `auto`, `on` or `off` |
| `network.max_events` | `500` | Event buffer per session |
| `security.restrict_to_authorized_scope` | `true` | Scope check before navigation |
| `security.block_unapproved_external_navigation` | `true` | Refuse redirects out of scope |
| `security.require_approval_for_sensitive_actions` | `true` | Submit and script need approval |
| `security.allow_private_networks` | `true` | Policy hint for private hosts |
| `security.max_script_length` | `4000` | Script size limit |
| `security.navigation_timeout` | `30` | Documented navigation budget |

## Operations

All browser calls go through `BrowserToolset`, which validates the input schema,
the session, the approval requirement and the parameters, then returns one
structured result:

```json
{
  "operation": "browser_navigate",
  "success": true,
  "status": "ok",
  "session_id": "9f2c1a7c0b44",
  "data": {"url": "http://127.0.0.1:8000/", "title": "Lab", "timed_out": false},
  "error": null,
  "duration": 0.42,
  "limits": {"page_load_timeout": 30, "script_timeout": 30}
}
```

`status` is `ok`, `rejected`, `blocked`, `needs_approval` or `error`.

| Operation | Parameters | Notes |
| --- | --- | --- |
| `browser_check` | - | Versions, compatibility, config, open sessions |
| `browser_start` | `headless`, `url` | Returns `session_id`; omit `headless` to use config |
| `browser_stop` | `session_id` | Closes the driver and deletes the profile |
| `browser_navigate` | `session_id`, `url` | http/https only, scope checked |
| `browser_get_page_info` | `session_id` | URL, title, viewport, tabs, cookies count |
| `browser_get_dom` | `session_id`, `selector`, `by`, `max_chars` | Document or one element |
| `browser_find_elements` | `session_id`, `selector`, `by`, `limit` | Describes each match |
| `browser_click` | `session_id`, `selector`, `by`, `wait` | Waits for clickable; a navigation outside scope is blocked |
| `browser_fill` | `session_id`, `selector`, `by`, `value`, `clear`, `sensitive` | Value always redacted in output |
| `browser_submit` | `session_id`, `selector`, `by` | Sensitive: needs approval |
| `browser_scroll` | `session_id`, `selector`, `by`, `x`, `y` | Pixels or element |
| `browser_get_links` | `session_id`, `limit`, `same_origin_only` | Absolute hrefs |
| `browser_get_forms` | `session_id`, `limit` | Action, method, fields, CSRF-like fields |
| `browser_get_cookies` | `session_id`, `include_values` | Values redacted by default |
| `browser_get_storage` | `session_id`, `kind`, `limit` | Keys with truncated values |
| `browser_get_navigation_history` | `session_id`, `limit` | Session history |
| `browser_get_network_events` | `session_id`, `limit`, `source` | `all`, `bidi` or `performance` |
| `browser_take_screenshot` | `session_id`, `full_page` | PNG under `data/artifacts/` |
| `browser_execute_script` | `session_id`, `script` | Restricted; sensitive |
| `browser_close_tab` | `session_id`, `handle` | Keeps one tab |
| `browser_switch_tab` | `session_id`, `handle`, `index` | Handle or zero based index |

Time limits come from the WebDriver configuration (`page_load_timeout`,
`script_timeout`) and from explicit waits. Resource cleanup happens in
`browser_stop`, in the idle sweep, and at platform shutdown.

### Restricted JavaScript

`browser_execute_script` wraps the fragment in a function and blocks `eval`,
the `Function` constructor, dynamic `import()`, `require()`, `fetch`,
`XMLHttpRequest`, `WebSocket`, `sendBeacon`, `indexedDB`, cookie writes,
`document.domain` writes and storage writes. Scripts are also capped at
`security.max_script_length` characters.

## Using it

### API

```bash
# diagnostics
curl -s -X POST http://127.0.0.1:8888/api/platform/browser/browser_check -d '{}' \
  -H 'Content-Type: application/json'

# open a session
curl -s -X POST http://127.0.0.1:8888/api/platform/browser/browser_start \
  -H 'Content-Type: application/json' \
  -d '{"target":"http://127.0.0.1:8000/","params":{"headless":true}}'

# use the returned session id
curl -s -X POST http://127.0.0.1:8888/api/platform/browser/browser_get_links \
  -H 'Content-Type: application/json' \
  -d '{"params":{"session_id":"<id>","limit":50}}'
```

### MCP

```text
browser_control(operation="browser_start", params_json="{\"url\":\"http://127.0.0.1:8000/\"}")
browser_control(operation="browser_get_forms", params_json="{\"session_id\":\"<id>\"}")
browser_control(operation="browser_stop", params_json="{\"session_id\":\"<id>\"}")
```

### Agent

```bash
curl -s -X POST http://127.0.0.1:8888/api/platform/agents/browser/run \
  -H 'Content-Type: application/json' \
  -d '{"target":"http://127.0.0.1:8000/","options":{"mode":"full"}}'
```

Modes: `recon`, `security` (default), `auth`, `interaction`, `full`.

Other agents use the same shared service with `{"browser": true}`: `recon`,
`web_security`, `api_security` and `bug_bounty`. No agent starts a second
Firefox without a reason.

## Network monitoring, honestly

Firefox support differs by version, so monitoring is detected, not assumed:

* **WebDriver BiDi** (when the session has it) gives request URLs, HTTP methods,
  response status codes and console messages.
* **The performance timeline** works everywhere and gives resource URLs,
  resource type, duration and transfer size. It gives no method and no status.

`browser_get_network_events` returns `capabilities` next to the events. When BiDi
is not active, `method` and `status` stay `null` and the note in
`capabilities.webdriver_bidi.reason` says why. Nothing is invented.

## Sessions and safety

* One temporary Firefox profile per session under `<data_dir>/browser_profiles`,
  deleted on close. The user's own profile is never used.
* `session.max_sessions` caps concurrency; the oldest idle session is closed by
  the sweep.
* Every URL is validated before navigation: scheme must be http or https, and
  the scope policy must allow the host.
* A redirect to a host outside the scope unloads the page (`about:blank`) and
  raises `BrowserNavigationBlocked`.
* Cookies and storage values are redacted unless the caller asks for them.
  Filled credentials are never echoed.
* Form submission and script execution can require the `sensitive_browser_action`
  approval. With `hexstrike.require_approval` on, the token is mandatory.
* A crashed WebDriver is detected by a health check, closed, and replaced by a
  fresh isolated session before the operation runs.

## Evidence

`BrowserAgent` and the module write evidence under `data/artifacts/`:

* a PNG screenshot,
* a DOM snapshot (`*.html`),
* a JSON file with the page info, navigation history, network summary, console
  messages, cookie names and flags, storage keys, and the browser and session
  metadata.

Each finding carries `Evidence` with the observation it came from, and an
informational "Browser evidence collected" finding links the files. `ReportAgent`
renders them, because artifacts and findings already live on the shared context.

## What it does not do

* No Chrome, Chromium or ChromeDriver, and no automatic fallback.
* No CAPTCHA solving, no brute force, no payload execution.
* Pattern matches (DOM sinks, redirect parameters, missing CSRF fields) are
  reported as indicators with low confidence. They are never called confirmed
  vulnerabilities.
* Session expiration and logout behaviour are described, not executed: those
  steps change server state.
* Browser automation does not replace HTTP and API testing. The web and API
  agents stay the primary path for those checks.

## Troubleshooting

| Message | Fix |
| --- | --- |
| `Selenium WebDriver is not installed` | `pip install 'selenium>=4.15,<5'` |
| `the Firefox executable was not found` | Install Firefox or set `firefox.binary_path` |
| `GeckoDriver was not found and auto_download is off` | Install GeckoDriver or set `geckodriver.path` |
| `GeckoDriver ... is too old for Firefox ...` | Upgrade GeckoDriver to 0.31 or newer |
| `The session limit is N` | Close a session with `browser_stop` |
| `Navigation left the authorized scope` | Add the host to the scope, or fix the redirect |
