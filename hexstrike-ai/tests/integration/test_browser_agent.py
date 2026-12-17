"""Integration tests for the browser agent.

A live run needs Firefox, GeckoDriver and Selenium. When any of them is missing
these tests skip, so the rest of the suite keeps running. They only talk to the
local lab server from tests/integration/conftest.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.browser import BrowserConfig  # noqa: E402
from integrations.browser import firefox as firefox_backend  # noqa: E402
from integrations.browser import geckodriver as geckodriver_backend  # noqa: E402
from integrations.browser import selenium as selenium_backend  # noqa: E402

FIREFOX = firefox_backend.resolve_binary("auto")
GECKODRIVER = geckodriver_backend.resolve_path("auto")
SELENIUM = selenium_backend.selenium_version()

requires_browser = pytest.mark.skipif(
    not (FIREFOX and GECKODRIVER and SELENIUM),
    reason=(
        "Firefox, GeckoDriver and Selenium are all required for a live browser test "
        f"(firefox={FIREFOX}, geckodriver={GECKODRIVER}, selenium={SELENIUM})"
    ),
)


def test_browser_agent_reports_real_dependency_state(platform, lab_server):
    """The dependency check always runs and never crashes the agent."""
    context, result = platform.run_agent("browser", f"{lab_server}/browser-lab")
    diagnostics = result.data.get("diagnostics")
    assert diagnostics is not None
    assert "firefox" in result.data["diagnostics"]
    browser = platform.modules.find("browser_automation")
    available = browser.manager.diagnostics()["available"]
    if available:
        assert result.status in ("completed", "failed")
    else:
        assert result.status == "failed"
        assert result.errors
        assert any("config/browser.yaml" in action for action in result.next_actions)


def test_browser_check_operation_is_available_without_a_browser(platform, lab_server):
    browser = platform.modules.find("browser_automation")
    context = platform.create_context(f"{lab_server}/browser-lab")
    outcome = browser.run_operation(context, "browser_check", {})
    assert outcome["success"] is True
    assert outcome["status"] == "ok"
    assert outcome["data"]["diagnostics"]["engine"] == "firefox"
    assert outcome["data"]["operations"]
    assert outcome["data"]["diagnostics"]["compatibility"]["status"] in (
        "ok", "warn", "unknown", "unsupported"
    )


def test_unknown_browser_operation_is_reported(platform, lab_server):
    browser = platform.modules.find("browser_automation")
    context = platform.create_context(f"{lab_server}/browser-lab")
    outcome = browser.run_operation(context, "browser_sudo", {})
    assert outcome["success"] is False
    assert outcome["error"]["type"] == "UnknownOperation"


@requires_browser
def test_browser_agent_recon_workflow(platform, lab_server):
    url = f"{lab_server}/browser-lab"
    context, result = platform.run_agent("browser", url, options={"mode": "recon"})
    assert result.status == "completed", result.errors
    summary = result.data["phases"]["recon"]["summary"]
    assert summary["links"] >= 1
    assert summary["forms"] == 1
    evidence = result.data["phases"]["recon"]["evidence"]
    assert Path(evidence["screenshot"]).exists()
    assert Path(evidence["dom_snapshot"]).exists()
    assert result.data["cleanup"]["closed"] is True


@requires_browser
def test_browser_session_isolation_and_cleanup(platform, lab_server):
    browser = platform.modules.find("browser_automation")
    context = platform.create_context(f"{lab_server}/browser-lab")
    session, _ = browser.open_session(context, {}, f"{lab_server}/browser-lab")
    second = browser.manager.start_session(scope=context.scope)
    assert session.profile_dir is not None and session.profile_dir.is_dir()
    assert session.profile_dir != second.profile_dir
    browser.manager.stop_session(second.id)
    assert not second.profile_dir.exists()
    browser.close_session(context, session.id)


@requires_browser
def test_browser_toolset_round_trip(platform, lab_server):
    browser = platform.modules.find("browser_automation")
    context = platform.create_context(f"{lab_server}/browser-lab")
    start = browser.run_operation(context, "browser_start", {})
    assert start["success"] is True, start["error"]
    session_id = start["data"]["session"]["session_id"]
    navigate = browser.run_operation(
        context, "browser_navigate", {"url": f"{lab_server}/browser-lab"}
    )
    assert navigate["success"] is True, navigate["error"]
    page = browser.run_operation(context, "browser_get_page_info", {})
    assert page["data"]["url"].endswith("/browser-lab")
    forms = browser.run_operation(context, "browser_get_forms", {})
    assert forms["data"]["count"] == 1
    events = browser.run_operation(context, "browser_get_network_events", {"limit": 10})
    assert "capabilities" in events["data"]
    shot = browser.run_operation(context, "browser_take_screenshot", {})
    assert Path(shot["data"]["path"]).exists()
    stopped = browser.run_operation(context, "browser_stop", {"session_id": session_id})
    assert stopped["data"]["closed"] is True


@requires_browser
def test_browser_agent_security_mode_on_local_lab(platform, lab_server):
    url = f"{lab_server}/browser-lab"
    context, result = platform.run_agent("browser", url, options={"mode": "security"})
    assert result.status == "completed", result.errors
    titles = {finding.title for finding in result.new_findings}
    assert "Browser evidence collected" in titles
    assert result.data["phases"]["analysis"]["observed_endpoints"] is not None


@requires_browser
def test_recon_agent_can_use_the_shared_browser(platform, lab_server):
    context, result = platform.run_agent(
        "recon", f"{lab_server}/browser-lab", options={"browser": True}
    )
    assert result.status == "completed", result.errors
    assert result.data["browser"].get("success") is True
    assert result.data["browser"]["data"]["links"]["count"] >= 1
    assert result.data["browser"]["data"]["endpoints"]


def test_browser_config_repository_document_is_valid():
    config = BrowserConfig.load(ROOT / "config" / "browser.yaml")
    assert config.engine == "firefox"
    assert config.geckodriver.auto_download is False
