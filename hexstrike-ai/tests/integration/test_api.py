from dataclasses import replace

import pytest

from api.app import create_app
from core.bootstrap import build_platform


@pytest.fixture
def client(settings, platform):
    app = create_app(settings, platform)
    return app.test_client()


def test_health_endpoints(client):
    legacy = client.get("/health")
    modular = client.get("/api/platform/health")
    assert legacy.status_code == 200
    assert legacy.get_json()["mode"] == "modular"
    assert modular.status_code == 200
    assert modular.get_json()["status"] == "healthy"
    assert "modules" in modular.get_json()


def test_agents_and_tools_listing(client):
    agents = client.get("/api/platform/agents").get_json()["agents"]
    names = {agent["name"] for agent in agents}
    assert {"recon", "reverse_engineering", "web_security", "api_security", "report"} <= names
    tools = client.get("/api/platform/tools").get_json()["tools"]
    assert any(tool["name"] == "nmap" and "available" in tool for tool in tools)


def test_web_agent_run_and_report(client, lab_server):
    response = client.post(
        "/api/platform/agents/web_security/run", json={"target": f"{lab_server}/"}
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "completed"
    titles = [finding["title"] for finding in body["new_findings"]]
    assert "Permissive CORS policy" in titles
    assert all(finding["evidence"] for finding in body["new_findings"])

    report = client.get(f"/api/platform/runs/{body['run_id']}/report?format=json")
    assert report.status_code == 200
    assert report.get_json()["report"]["findings"]
    markdown = client.get(f"/api/platform/runs/{body['run_id']}/report")
    assert markdown.status_code == 200
    assert b"Security Assessment Report" in markdown.data


def test_invalid_payload_rejected(client):
    response = client.post("/api/platform/agents/web_security/run", json=["not", "an", "object"])
    assert response.status_code == 400
    assert "JSON object" in response.get_json()["error"]


def test_unknown_agent_returns_404(client):
    response = client.post("/api/platform/agents/does_not_exist/run", json={"target": "127.0.0.1"})
    assert response.status_code == 404


def test_public_target_blocked_by_policy(client):
    response = client.post("/api/platform/agents/web_security/run", json={"target": "https://example.com"})
    assert response.status_code == 200
    assert response.get_json()["status"] == "rejected"


def test_api_token_required(settings):
    secured = replace(settings, api_token="api-token-value")
    app = create_app(secured, build_platform(secured))
    client = app.test_client()
    assert client.get("/health").status_code == 200
    assert client.get("/api/platform/agents").status_code == 401
    allowed = client.get("/api/platform/agents", headers={"Authorization": "Bearer api-token-value"})
    assert allowed.status_code == 200


def test_active_testing_requires_approval(lab_server):
    protected = replace(
        build_platform.__globals__["get_settings"](),
        data_dir=__import__("pathlib").Path("/tmp/hexstrike-approval-test"),
        require_approval=True,
        approval_token="approve-me",
        cache_enabled=False,
    )
    platform = build_platform(protected)
    client = create_app(protected, platform).test_client()
    payload = {"target": f"{lab_server}/", "options": {"active": True}}
    denied = client.post("/api/platform/agents/web_security/run", json=payload)
    assert denied.status_code == 403
    assert "approval" in denied.get_json()["error"].lower()

    allowed = client.post(
        "/api/platform/agents/web_security/run",
        json=payload,
        headers={"X-Approval-Token": "approve-me"},
    )
    assert allowed.status_code == 200
    assert allowed.get_json()["status"] == "completed"


def test_module_endpoint_runs_web_analysis(client, lab_server):
    response = client.post(
        "/api/platform/modules/web_security/analyze",
        json={"target": f"{lab_server}/"},
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body["result"]["module"] == "web_security"
    assert body["result"]["findings"]


def test_module_endpoint_requires_target(client):
    response = client.post("/api/platform/modules/web_security/analyze", json={})
    assert response.status_code == 400


def test_browser_operations_are_listed(client):
    response = client.get("/api/platform/browser")
    assert response.status_code == 200
    body = response.get_json()
    assert body["engine"] == "firefox"
    names = {operation["name"] for operation in body["operations"]}
    assert {
        "browser_check", "browser_start", "browser_navigate", "browser_get_dom",
        "browser_execute_script", "browser_take_screenshot",
    } <= names
    for operation in body["operations"]:
        assert "parameters" in operation
        assert "requires_session" in operation


def test_browser_check_operation_runs(client):
    response = client.post("/api/platform/browser/browser_check", json={})
    assert response.status_code == 200
    body = response.get_json()
    assert body["operation"] == "browser_check"
    assert body["success"] is True
    diagnostics = body["data"]["diagnostics"]
    assert diagnostics["engine"] == "firefox"
    assert "firefox" in diagnostics and "geckodriver" in diagnostics


def test_browser_operation_requires_a_session(client):
    response = client.post(
        "/api/platform/browser/browser_get_page_info", json={"params": {}}
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body["success"] is False
    assert body["status"] in ("rejected", "error")
    assert body["error"]["message"]
