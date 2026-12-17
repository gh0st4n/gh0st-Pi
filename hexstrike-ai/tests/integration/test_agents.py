import json
from pathlib import Path


def test_reverse_engineering_agent_analyzes_real_binary(platform):
    context, result = platform.run_agent(
        "reverse_engineering", "/bin/true", options={"binary": "/bin/true"}
    )
    assert result.status == "completed"
    module_data = result.data["module_result"]["data"]
    assert module_data["binary"]["format"] == "elf"
    tools_run = {record.tool for record in context.tool_records}
    assert {"strings", "objdump", "radare2"} <= tools_run
    artifact = module_data.get("artifact")
    assert artifact and Path(artifact).exists()
    assert json.loads(Path(artifact).read_text())["binary"]["format"] == "elf"


def test_exploit_agent_generates_poc_artifact(platform, lab_server):
    context, web_result = platform.run_agent("web_security", f"{lab_server}/")
    assert web_result.new_findings
    finding_id = web_result.new_findings[0].id
    context, result = platform.run_agent(
        "exploit_research",
        options={"finding_id": finding_id},
        context=context,
    )
    assert result.status == "completed"
    artifact = result.data["module_result"]["data"].get("artifact")
    assert artifact and Path(artifact).exists()
    script = Path(artifact).read_text()
    assert "NOT EXECUTED" in script
    assert "from pwn import" in script


def test_api_security_jwt_analysis(platform):
    token = (
        "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0."
        "eyJzdWIiOiIxMjMiLCJyb2xlIjoiYWRtaW4ifQ."
    )
    _, result = platform.run_agent(
        "api_security", options={"jwt": token, "target": "http://127.0.0.1:9/"}
    )
    assert result.status == "completed"
    assert any("unsigned" in finding.title.lower() for finding in result.new_findings)


def test_bug_bounty_workflow_scope_and_duplicates(platform, lab_server):
    scope = {"in_scope": ["127.0.0.1"], "out_of_scope": []}
    _, first = platform.run_agent("bug_bounty", f"{lab_server}/", options={"scope": scope})
    assert first.status == "completed"
    assert first.data["module_result"]["data"]["in_scope"] is True
    assert first.new_findings

    _, second = platform.run_agent("bug_bounty", f"{lab_server}/", options={"scope": scope})
    assert second.data["module_result"]["data"]["duplicate_fingerprints"]


def test_bug_bounty_rejects_out_of_scope_target(platform, lab_server):
    _, result = platform.run_agent(
        "bug_bounty", f"{lab_server}/", options={"scope": {"in_scope": ["example.com"]}}
    )
    assert result.status == "rejected"
    assert result.errors


def test_report_agent_writes_markdown(platform, lab_server):
    context, _ = platform.run_agent("web_security", f"{lab_server}/")
    _, result = platform.run_agent("report", options={"format": "markdown"}, context=context)
    assert result.status == "completed"
    artifact = result.data["artifact"]
    assert Path(artifact).exists()
    assert "Security Assessment Report" in Path(artifact).read_text()


def test_agent_without_required_input_is_rejected(platform):
    _, result = platform.run_agent("reverse_engineering", options={})
    assert result.status == "rejected"
    assert result.errors
