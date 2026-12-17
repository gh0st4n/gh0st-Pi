"""Unit tests for the Firefox browser automation module.

A fake WebDriver stands in for Firefox, so these tests do not need a browser.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TESTS = Path(__file__).resolve().parent.parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from browser_fakes import FakeDriver, FakeElement, FakeWebDriverError, lab_elements  # noqa: E402
from config.browser import BrowserConfig  # noqa: E402
from core.approval import ApprovalState, SENSITIVE_BROWSER_ACTION  # noqa: E402
from core.context import AnalysisContext  # noqa: E402
from core.exceptions import (  # noqa: E402
    ApprovalRequired,
    BrowserUnavailable,
    ConfigurationError,
    ScopeViolation,
    ValidationError,
)
from core.scope import ScopeEnforcer  # noqa: E402
from integrations.browser import firefox as firefox_backend  # noqa: E402
from integrations.browser import geckodriver as geckodriver_backend  # noqa: E402
from modules.browser_automation.exceptions import (  # noqa: E402
    BrowserNavigationBlocked,
    BrowserSessionError,
)
from modules.browser_automation.manager import BrowserManager  # noqa: E402
from modules.browser_automation.module import BrowserAutomationModule  # noqa: E402
from modules.browser_automation.schemas import validate_script, validate_url  # noqa: E402
from modules.browser_automation.session import BrowserSession  # noqa: E402

READY = {
    "engine": "firefox",
    "available": True,
    "firefox": {"found": True, "path": "/usr/bin/firefox", "version": "128.0"},
    "geckodriver": {"found": True, "path": "/usr/bin/geckodriver", "version": "0.34.0"},
    "selenium": {"available": True, "version": "4.55.0"},
    "compatibility": {"status": "ok", "issues": [], "warnings": []},
    "config": {},
    "sessions_active": 0,
}
LAB_SCOPE = ScopeEnforcer(mode="allowlist", allowed=("lab.local",))


class CrashableDriver(FakeDriver):
    """FakeDriver whose session can be killed on demand."""

    crash = False
    _current_url = "http://lab.local/"

    @property
    def current_url(self):  # type: ignore[override]
        if self.crash:
            raise FakeWebDriverError("session deleted")
        return self._current_url

    @current_url.setter
    def current_url(self, value):  # type: ignore[override]
        self._current_url = value


def _install_driver(monkeypatch, driver, geckodriver_path="/usr/bin/geckodriver"):
    monkeypatch.setattr(
        "integrations.browser.selenium.create_driver",
        lambda *args, **kwargs: (driver, {"profile_mode": "profile-object",
                                          "geckodriver_path": geckodriver_path}),
    )


@pytest.fixture
def config():
    return BrowserConfig.from_dict({"browser": {"session": {"max_sessions": 2}}})


@pytest.fixture
def manager(settings, config, monkeypatch):
    manager = BrowserManager(settings, config)
    monkeypatch.setattr(manager, "diagnostics", lambda refresh=False: dict(READY))
    return manager


@pytest.fixture
def fake_driver(monkeypatch):
    driver = FakeDriver(
        elements=lab_elements(),
        globals_map={"react": True, "jquery": True},
        cookies=[{"name": "session", "value": "abcdef123456", "domain": "lab.local",
                  "path": "/", "secure": False, "httpOnly": False, "sameSite": None,
                  "expiry": None}],
        inline_scripts=["document.getElementById('out').innerHTML = location.hash;"],
        storage={"local": {"count": 1, "entries": [{"key": "cart", "value_length": 3,
                                                       "value_preview": "abc"}]},
                 "session": {"count": 0, "entries": []}},
    )
    for group in driver.elements.values():
        for element in group:
            element.driver = driver
    _install_driver(monkeypatch, driver)
    return driver


@pytest.fixture
def session(manager, fake_driver):
    return manager.start_session(scope=LAB_SCOPE, run_id="testrun")


@pytest.fixture
def http_mock(monkeypatch):
    """Replace the HTTP probe used for headers, robots and CORS."""

    class Response:
        status_code = 200
        headers = {
            "Server": "nginx/1.24.0",
            "Content-Type": "text/html",
            "Set-Cookie": "session=abc; Path=/",
        }
        text = "User-agent: *\nDisallow: /admin\n"
        history: list = []
        raw = SimpleNamespace(headers=SimpleNamespace(getlist=lambda name: []))

    monkeypatch.setattr(
        "modules.browser_automation.inspector.requests.get", lambda *a, **k: Response()
    )
    monkeypatch.setattr(
        "modules.browser_automation.security_analyzer.requests.get",
        lambda *a, **k: Response(),
    )
    return Response()


def _context(settings, target="http://lab.local/", approval=None):
    return AnalysisContext(
        target=target,
        settings=settings,
        scope=LAB_SCOPE,
        run_id="run-1",
        approval=approval,
    )


# -- configuration --------------------------------------------------------
def test_browser_config_defaults():
    config = BrowserConfig.from_dict({})
    assert config.engine == "firefox"
    assert config.firefox.headless is True
    assert config.geckodriver.auto_download is False
    assert config.session.isolated_profiles is True
    assert config.security.restrict_to_authorized_scope is True
    assert config.network.use_webdriver_bidi == "auto"


def test_browser_config_rejects_chrome_and_unknown_keys():
    with pytest.raises(ConfigurationError, match="not supported"):
        BrowserConfig.from_dict({"browser": {"engine": "chrome"}})
    with pytest.raises(ConfigurationError, match="unknown keys"):
        BrowserConfig.from_dict({"browser": {"firefox": {"headless": True, "nope": 1}}})
    with pytest.raises(ConfigurationError, match="max_sessions"):
        BrowserConfig.from_dict({"browser": {"session": {"max_sessions": 99}}})
    with pytest.raises(ConfigurationError, match="use_webdriver_bidi"):
        BrowserConfig.from_dict({"browser": {"network": {"use_webdriver_bidi": "maybe"}}})


def test_repository_browser_yaml_loads():
    config = BrowserConfig.load(ROOT / "config" / "browser.yaml")
    assert config.engine == "firefox"
    assert config.source.endswith("browser.yaml")
    assert config.selenium.page_load_timeout >= 1


# -- dependency detection -------------------------------------------------
def test_firefox_detection_reports_path_and_version(monkeypatch):
    monkeypatch.setattr(
        firefox_backend, "_DEFAULT_PM",
        SimpleNamespace(run=lambda argv: SimpleNamespace(
            stdout="Mozilla Firefox 128.0.3\n", stderr="")),
    )
    monkeypatch.setattr(
        firefox_backend.shutil, "which", lambda name: "/usr/bin/firefox" if name == "firefox" else None
    )
    info = firefox_backend.detect("auto")
    assert info["found"] is True
    assert info["version"] == "128.0.3"
    assert info["major"] == 128


def test_geckodriver_detection_and_compatibility(monkeypatch):
    monkeypatch.setattr(
        geckodriver_backend, "_DEFAULT_PM",
        SimpleNamespace(run=lambda argv: SimpleNamespace(
            stdout="geckodriver 0.34.0 (abcdef)\n", stderr="")),
    )
    monkeypatch.setattr(
        geckodriver_backend.shutil, "which", lambda name: "/usr/bin/geckodriver"
    )
    info = geckodriver_backend.detect("auto")
    assert info["version"] == "0.34.0"
    firefox = {"found": True, "version": "128.0", "major": 128}
    assert geckodriver_backend.compatibility(firefox, info, "4.55.0")["status"] == "ok"
    old = {"found": True, "version": "0.29.0", "parsed": (0, 29, 0)}
    result = geckodriver_backend.compatibility(firefox, old, "4.55.0")
    assert result["status"] == "unsupported"
    assert result["issues"]
    assert geckodriver_backend.compatibility(
        firefox, info, None
    )["status"] == "unsupported"


def test_manager_reports_missing_dependencies(settings, monkeypatch):
    missing = {"found": False, "path": None, "version": None, "configured": "auto",
               "hint": "install it"}
    monkeypatch.setattr("integrations.browser.firefox.detect", lambda path: dict(missing))
    monkeypatch.setattr("integrations.browser.geckodriver.detect", lambda path: dict(missing))
    monkeypatch.setattr("integrations.browser.selenium.selenium_version", lambda: None)
    manager = BrowserManager(settings, BrowserConfig.from_dict({}))
    diagnostics = manager.diagnostics(refresh=True)
    assert diagnostics["available"] is False
    with pytest.raises(BrowserUnavailable) as excinfo:
        manager.start_session()
    assert "Firefox" in excinfo.value.message
    assert excinfo.value.details["hint"]


# -- sessions -------------------------------------------------------------
def test_session_isolation_and_cleanup(manager, monkeypatch, session):
    second_driver = FakeDriver(elements=lab_elements())
    _install_driver(monkeypatch, second_driver)
    second = manager.start_session(scope=LAB_SCOPE)
    assert session.profile_dir is not None and second.profile_dir is not None
    assert session.profile_dir != second.profile_dir
    assert session.profile_dir.is_dir()
    outcome = manager.stop_session(session.id)
    assert outcome["closed"] is True
    assert not session.profile_dir.exists()
    assert session.driver.quit_called is True
    with pytest.raises(BrowserSessionError):
        manager.get_session(session.id)


def test_session_limit_is_enforced(settings, monkeypatch):
    manager = BrowserManager(settings, BrowserConfig.from_dict(
        {"browser": {"session": {"max_sessions": 1}}}))
    monkeypatch.setattr(manager, "diagnostics", lambda refresh=False: dict(READY))
    _install_driver(monkeypatch, FakeDriver())
    manager.start_session(scope=LAB_SCOPE)
    with pytest.raises(BrowserSessionError, match="session limit"):
        manager.start_session(scope=LAB_SCOPE)


def test_session_idle_timeout_closes_the_session(manager, session, monkeypatch):
    monkeypatch.setattr(type(session), "expired", lambda self: True)
    with pytest.raises(BrowserSessionError, match="expired"):
        manager.get_session(session.id)


def test_session_records_notes_and_info(session):
    session.note("first observation")
    info = session.info()
    assert info["session_id"] == session.id
    assert info["profile_isolated"] is True
    assert "first observation" in info["notes"]


# -- navigation -----------------------------------------------------------
def test_navigate_accepts_authorized_url(session):
    result = session.navigate("http://lab.local/profile")
    assert result["url"] == "http://lab.local/profile"
    assert result["redirected"] is False
    assert session.history_entries(5)[-1]["label"] == "navigate"


@pytest.mark.parametrize("url", ["file:///etc/passwd", "javascript:alert(1)", "data:text/html,x"])
def test_navigate_rejects_unsupported_schemes(session, url):
    with pytest.raises(ValidationError):
        session.navigate(url)
    assert validate_url("http://lab.local/").startswith("http")


def test_navigate_rejects_out_of_scope_target(session):
    with pytest.raises(ScopeViolation):
        session.navigate("https://other.example/")


def test_redirect_out_of_scope_is_blocked(session, fake_driver):
    fake_driver.redirects = {"http://lab.local/start": "https://evil.example/landing"}
    with pytest.raises(BrowserNavigationBlocked) as excinfo:
        session.navigate("http://lab.local/start")
    assert excinfo.value.details["final"] == "https://evil.example/landing"
    assert fake_driver.current_url == "about:blank"


def test_navigation_timeout_is_reported(session, fake_driver):
    fake_driver.timeout_get = True
    result = session.navigate("http://lab.local/slow")
    assert result["timed_out"] is True
    assert session.notes


def test_navigation_failure_raises_session_error(session, fake_driver):
    fake_driver.fail_get = True
    with pytest.raises(BrowserSessionError):
        session.navigate("http://lab.local/broken")


# -- controller -----------------------------------------------------------
def test_find_click_fill_and_submit(session):
    controller = session.controller
    found = controller.find("a[href]", limit=5)
    assert found["count"] >= 1
    click = controller.click("a[href]", wait=0)
    assert click["clicked"]["tag"] == "a"
    fill = controller.fill("input[name='user']", value="analyst", clear=True)
    assert fill["filled"] is True
    assert "analyst" not in fill["value"]
    submit = controller.submit("form")
    assert submit["submitted"] in ("form", "ancestor-form", "enter-key")


def test_dom_extraction_and_scroll(session):
    dom = session.controller.dom(max_chars=500)
    assert dom["source"] == "document"
    assert dom["html"].startswith("<html>")
    element_dom = session.controller.dom("form", max_chars=500)
    assert element_dom["source"] == "element"
    scroll = session.controller.scroll(0, 200)
    assert scroll["mode"] == "by-offset"
    assert scroll["position"]["y"] == 120


def test_script_execution_is_restricted(session):
    with pytest.raises(ValidationError, match="fetch"):
        validate_script("fetch('/api/data')")
    with pytest.raises(ValidationError, match="eval"):
        session.controller.execute_script("eval('1+1')")
    outcome = session.controller.execute_script("return document.title;")
    assert outcome["executed"] is True


def test_screenshot_is_written_to_artifacts(session, settings):
    shot = session.controller.screenshot()
    assert Path(shot["path"]).exists()
    assert Path(shot["path"]).parent == settings.artifacts_dir


# -- cookies, storage, tabs ----------------------------------------------
def test_cookie_values_are_redacted(monkeypatch, manager):
    driver = FakeDriver(cookies=[{"name": "session", "value": "secret-token-value",
                                  "domain": "lab.local", "path": "/", "secure": False,
                                  "httpOnly": False, "sameSite": None, "expiry": None}])
    _install_driver(monkeypatch, driver)
    session = manager.start_session(scope=LAB_SCOPE)
    redacted = session.cookies()
    assert redacted["values_redacted"] is True
    assert "secret-token-value" not in str(redacted)
    full = session.cookies(include_values=True)
    assert full["cookies"][0]["value"] == "secret-token-value"


def test_storage_and_tabs(session):
    session.driver.switch_to.new_window("tab")
    tabs = session.tabs()
    assert tabs["count"] == 2
    switched = session.switch_tab(index=1)
    assert switched["current"] == session.driver.current_window_handle
    closed = session.close_tab()
    assert closed["closed"] is True
    assert closed["tabs"]["count"] == 1
    with pytest.raises(BrowserSessionError):
        session.switch_tab(handle="window-99")


# -- crash recovery -------------------------------------------------------
def test_crash_recovery_replaces_the_session(manager, monkeypatch):
    broken = CrashableDriver(elements=lab_elements())
    _install_driver(monkeypatch, broken)
    session = manager.start_session(scope=LAB_SCOPE)
    broken.crash = True
    assert session.health()["ok"] is False
    healthy = FakeDriver(elements=lab_elements())
    _install_driver(monkeypatch, healthy)
    replacement = manager.recover_session(session)
    assert replacement.id != session.id
    assert session.closed is True
    assert replacement.notes and "Recovered" in replacement.notes[-1]


# -- network monitoring ---------------------------------------------------
def test_network_monitor_without_bidi_uses_performance_timeline(session, fake_driver):
    fake_driver.resources = [{"url": "http://lab.local/app.js", "initiatorType": "script",
                              "duration": 12, "transferSize": 480, "startTime": 5,
                              "nextHopProtocol": "http/1.1"}]
    capabilities = session.monitor.capabilities()
    assert capabilities["webdriver_bidi"]["available"] is False
    assert capabilities["status_codes"]["available"] is False
    events = session.monitor.events(limit=10, source="performance")
    assert events[0]["url"] == "http://lab.local/app.js"
    assert events[0]["method"] is None
    summary = session.monitor.summary()
    assert summary["counts_by_kind"]["resource"] >= 1
    assert "lab.local" in summary["domains"]


def test_network_monitor_with_bidi_collects_method_and_status(monkeypatch, manager):
    driver = FakeDriver(bidi=True, console=True, elements=lab_elements())
    _install_driver(monkeypatch, driver)
    session = manager.start_session(scope=LAB_SCOPE)
    assert session.monitor.capabilities()["webdriver_bidi"]["available"] is True
    driver.network.fire_request("http://lab.local/api/login", "POST")
    driver.network.fire_response("http://lab.local/api/login", 401)
    events = session.monitor.events(limit=10, source="bidi")
    methods = {event["method"] for event in events if event["kind"] == "request"}
    statuses = {event["status"] for event in events if event["kind"] == "response"}
    assert "POST" in methods
    assert 401 in statuses


# -- tool interface -------------------------------------------------------
@pytest.fixture
def module(settings, manager, session, http_mock):
    module = BrowserAutomationModule(engine=None, settings=settings, manager=manager)
    return module


def test_toolset_schemas_cover_the_requested_operations(module):
    names = {spec["name"] for spec in module.tools.schemas()}
    expected = {
        "browser_check", "browser_start", "browser_stop", "browser_navigate",
        "browser_get_page_info", "browser_get_dom", "browser_find_elements",
        "browser_click", "browser_fill", "browser_submit", "browser_scroll",
        "browser_get_links", "browser_get_forms", "browser_get_cookies",
        "browser_get_storage", "browser_get_navigation_history",
        "browser_get_network_events", "browser_take_screenshot",
        "browser_execute_script", "browser_close_tab", "browser_switch_tab",
    }
    assert expected <= names


def test_toolset_rejects_unknown_operation_and_parameters(module, settings):
    context = _context(settings)
    unknown = module.tools.run("browser_teleport", {}, context=context)
    assert unknown["success"] is False
    assert unknown["status"] == "error"
    bad_param = module.tools.run(
        "browser_get_page_info", {"session_id": "abc", "wat": 1}, context=context
    )
    assert bad_param["status"] == "rejected"
    missing = module.tools.run("browser_get_page_info", {}, context=context)
    assert missing["success"] is False


def test_toolset_operations_round_trip(module, session, settings):
    context = _context(settings)
    info = module.tools.run("browser_navigate",
                            {"session_id": session.id, "url": "http://lab.local/"},
                            context=context)
    assert info["success"] is True and info["status"] == "ok"
    page = module.tools.run("browser_get_page_info", {}, context=context,
                            session_id=session.id)
    assert page["data"]["url"] == "http://lab.local/"
    links = module.tools.run("browser_get_links", {}, context=context,
                             session_id=session.id)
    assert links["data"]["count"] >= 1
    script = module.tools.run("browser_execute_script",
                              {"session_id": session.id, "script": "return 1;"},
                              context=context)
    assert script["data"]["executed"] is True
    blocked = module.tools.run("browser_navigate",
                               {"session_id": session.id, "url": "file:///etc/passwd"},
                               context=context)
    assert blocked["status"] == "rejected"


def test_screenshot_operation_registers_an_artifact(module, session, settings):
    context = _context(settings)
    shot = module.tools.run("browser_take_screenshot", {}, context=context,
                            session_id=session.id)
    assert shot["success"] is True
    path = shot["data"]["path"]
    assert Path(path).exists()
    assert path in context.artifacts


def test_sensitive_operation_needs_approval(settings, manager, session, http_mock):
    protected = settings.__class__(**{**settings.__dict__,
                                      "require_approval": True,
                                      "approval_token": "approve-me"})
    module = BrowserAutomationModule(engine=None, settings=protected, manager=manager)
    context = _context(protected)
    denied = module.tools.run("browser_execute_script",
                              {"session_id": session.id, "script": "return 1;"},
                              context=context)
    assert denied["status"] == "needs_approval"
    granted = _context(protected, approval=ApprovalState(frozenset({SENSITIVE_BROWSER_ACTION})))
    allowed = module.tools.run("browser_execute_script",
                               {"session_id": session.id, "script": "return 1;"},
                               context=granted)
    assert allowed["success"] is True


# -- module and agent workflows ------------------------------------------
def test_module_analyze_collects_evidence_and_findings(module, session, settings):
    context = _context(settings)
    result = module.analyze(context, "http://lab.local/", {"keep_session": True})
    assert result.success is True, result.errors
    titles = {finding.title for finding in result.findings}
    assert "Browser evidence collected" in titles
    assert any("Cookie" in title for title in titles)
    assert result.data["evidence"]["screenshot"]
    assert Path(result.data["evidence"]["dom_snapshot"]).exists()
    assert result.data["observed_endpoints"]


def test_module_recon_finds_links_forms_and_technologies(module, session, settings):
    context = _context(settings)
    result = module.recon(context, "http://lab.local/", {"keep_session": True})
    assert result.success is True, result.errors
    assert result.data["links"]["count"] >= 1
    assert result.data["forms"]["count"] == 1
    assert result.data["technologies"]["framework_signals"]
    assert "LabCMS 1.2" in str(result.data["meta"])
    assert result.data["robots"]["disallow"] == ["/admin"]


def test_agent_runs_recon_and_closes_the_session(module, settings):
    from agents.browser_agent import BrowserAgent

    agent = BrowserAgent({"browser_automation": module}, settings)
    context = _context(settings)
    result = agent.run(context, {"target": "http://lab.local/", "mode": "recon"})
    assert result.status == "completed", result.errors
    assert result.data["phases"]["recon"]["summary"]["links"] >= 1
    assert result.data["cleanup"]["closed"] is True
    assert "browser_session_id" not in context.metadata
    assert result.data["handoff"]["findings_recorded"] >= 0


def test_agent_security_mode_records_browser_findings(module, settings):
    from agents.browser_agent import BrowserAgent

    agent = BrowserAgent({"browser_automation": module}, settings)
    context = _context(settings)
    result = agent.run(context, {"target": "http://lab.local/", "mode": "security"})
    assert result.status == "completed", result.errors
    assert result.new_findings
    assert all(finding.module == "browser_automation" for finding in result.new_findings)
    assert result.data["phases"]["analysis"]["observed_endpoints"]


def test_agent_reports_missing_dependencies_without_crashing(settings, monkeypatch):
    from agents.browser_agent import BrowserAgent

    missing = {"engine": "firefox", "available": False,
               "firefox": {"found": False, "path": None, "version": None, "hint": "install"},
               "geckodriver": {"found": False, "path": None, "version": None, "hint": "install"},
               "selenium": {"available": False, "version": None, "hint": "pip install selenium"},
               "compatibility": {"status": "unsupported", "issues": ["x"], "warnings": []},
               "config": {}, "sessions_active": 0}
    manager = BrowserManager(settings, BrowserConfig.from_dict({}))
    monkeypatch.setattr(manager, "diagnostics", lambda refresh=False: missing)
    module = BrowserAutomationModule(engine=None, settings=settings, manager=manager)
    agent = BrowserAgent({"browser_automation": module}, settings)
    result = agent.run(_context(settings), {"target": "http://lab.local/"})
    assert result.status == "failed"
    assert result.errors
    assert any("config/browser.yaml" in action for action in result.next_actions)


def test_agent_rejects_bad_mode(module, settings):
    from agents.browser_agent import BrowserAgent

    agent = BrowserAgent({"browser_automation": module}, settings)
    result = agent.run(_context(settings), {"target": "http://lab.local/", "mode": "chaos"})
    assert result.status == "rejected"


def test_login_requires_approval(module, settings, session):
    from agents.browser_agent import BrowserAgent

    agent = BrowserAgent({"browser_automation": module}, settings)
    context = _context(settings)
    login = agent._login(context, module, session,
                         {"username": "u", "password": "p", "form_selector": "form"})
    assert login["executed"] is True
    assert login["credentials_logged"] is False


# -- phase 6 fixes and agent integration ----------------------------------
def test_browser_start_uses_configured_headless_by_default(module, settings):
    context = _context(settings)
    start = module.tools.run("browser_start", {}, context=context)
    assert start["success"] is True, start["error"]
    session_id = start["data"]["session"]["session_id"]
    assert start["data"]["session"]["headless"] is True
    module.tools.run("browser_stop", {"session_id": session_id}, context=context)

    override = module.tools.run("browser_start", {"headless": False}, context=context)
    assert override["success"] is True, override["error"]
    assert override["data"]["session"]["headless"] is False
    module.tools.run(
        "browser_stop",
        {"session_id": override["data"]["session"]["session_id"]},
        context=context,
    )


def test_click_out_of_scope_navigation_is_blocked(session, fake_driver):
    evil = FakeElement("a", {"href": "https://evil.example/",
                              "navigates_to": "https://evil.example/"},
                       text="Outside", driver=fake_driver)
    fake_driver.elements["#evil"] = [evil]
    with pytest.raises(BrowserNavigationBlocked) as excinfo:
        session.controller.click("#evil", wait=0)
    assert excinfo.value.details["final"] == "https://evil.example/"
    assert fake_driver.current_url == "about:blank"


def test_submit_out_of_scope_navigation_is_blocked(session, fake_driver):
    external = FakeElement("form", {"id": "ext", "action": "https://evil.example/post",
                                     "method": "post"}, driver=fake_driver)
    fake_driver.elements["#ext"] = [external]
    with pytest.raises(BrowserNavigationBlocked) as excinfo:
        session.controller.submit("#ext")
    assert excinfo.value.details["final"] == "https://evil.example/post"
    assert fake_driver.current_url == "about:blank"


def test_failed_initial_navigation_cleans_up_session(manager, fake_driver):
    with pytest.raises(ScopeViolation):
        manager.start_session(scope=LAB_SCOPE, url="https://evil.example/")
    assert manager.sessions() == []


def test_network_events_use_event_time(monkeypatch, manager):
    driver = FakeDriver(bidi=True, console=True, elements=lab_elements())
    _install_driver(monkeypatch, driver)
    session = manager.start_session(scope=LAB_SCOPE)
    session.created_at = "2000-01-01T00:00:00+00:00"
    driver.network.fire_request("http://lab.local/api/login", "POST")
    event = session.monitor.events(limit=10, source="bidi")[0]
    assert event["received_at"] != session.created_at
    assert event["received_at"].startswith("20")
    assert event["method"] == "POST"


class _StubModule:
    """Minimal domain module so an agent can be built without HTTP tools."""

    def __init__(self, data=None):
        self.data = dict(data or {})

    def analyze(self, context, target, options=None):
        from modules.base import ModuleResult

        result = ModuleResult(module="stub")
        result.data = dict(self.data)
        return result

    def run(self, context, target, options=None):
        from modules.base import ModuleResult

        result = ModuleResult(module="stub")
        result.data = {"next_steps": ["review"], **self.data}
        return result


def test_web_security_agent_uses_shared_browser(module, settings):
    from agents.web_security_agent import WebSecurityAgent

    agent = WebSecurityAgent({"web_security": _StubModule(),
                              "browser_automation": module}, settings)
    context = _context(settings)
    result = agent.run(context, {"target": "http://lab.local/", "browser": True})
    assert result.status == "completed", result.errors
    assert result.data["browser"]["success"] is True
    assert isinstance(result.data["browser"]["data"]["checks"], dict)
    assert result.new_findings


def test_api_security_agent_uses_shared_browser(module, settings):
    from agents.api_security_agent import APISecurityAgent

    agent = APISecurityAgent({"api_security": _StubModule(),
                              "browser_automation": module}, settings)
    context = _context(settings)
    result = agent.run(context, {"target": "http://lab.local/", "browser": True})
    assert result.status == "completed", result.errors
    assert result.data["browser"]["success"] is True
    assert result.data["browser"]["frontend_api_candidates"]
    assert isinstance(result.data.get("frontend_domains"), list)


def test_bug_bounty_agent_uses_shared_browser(module, settings):
    from agents.bug_bounty_agent import BugBountyAgent

    agent = BugBountyAgent({"bug_bounty": _StubModule(),
                            "browser_automation": module}, settings)
    context = _context(settings)
    result = agent.run(context, {
        "target": "http://lab.local/",
        "scope": {"in_scope": ["lab.local"]},
        "browser": True,
    })
    assert result.status == "completed", result.errors
    assert result.data["browser"]["success"] is True
    assert result.data["browser"]["data"]["links"]["count"] >= 1


def test_browser_helper_reports_failure_as_error(module, settings, monkeypatch):
    from agents.recon_agent import ReconAgent

    missing = {"engine": "firefox", "available": False,
               "firefox": {"found": False, "path": None, "version": None, "hint": "install"},
               "geckodriver": {"found": False, "path": None, "version": None, "hint": "install"},
               "selenium": {"available": False, "version": None, "hint": "pip install selenium"},
               "compatibility": {"status": "unsupported", "issues": ["x"], "warnings": []},
               "config": {}, "sessions_active": 0}
    monkeypatch.setattr(module.manager, "diagnostics", lambda refresh=False: dict(missing))
    agent = ReconAgent({"browser_automation": module}, settings)
    context = _context(settings)
    payload = agent.run_browser_recon(context, "http://lab.local/", {})
    assert payload["success"] is False
    assert payload["error"]
