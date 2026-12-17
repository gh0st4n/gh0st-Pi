"""Runtime tests for the new ffuf and subfinder adapters through agents."""

import os


def _fake_binary(tmp_path, name, body):
    path = tmp_path / name
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_recon_agent_uses_subfinder_adapter(platform, lab_server, tmp_path, monkeypatch):
    _fake_binary(
        tmp_path,
        "subfinder",
        "printf '%s\\n' '{\"host\": \"api.example.test\", \"source\": \"crtsh\"}'\n",
    )
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ.get('PATH', '')}")
    _, result = platform.run_agent(
        "recon", f"{lab_server}/", options={"subdomains": True}
    )
    assert result.status == "completed", result.errors
    subdomains = result.data["subdomains"]
    assert subdomains["success"] is True
    assert subdomains["data"]["subdomains"] == ["api.example.test"]
    assert any("subdomains discovered" in f.title for f in result.new_findings)


def test_web_agent_uses_ffuf_adapter_when_requested(platform, lab_server, tmp_path, monkeypatch):
    _fake_binary(
        tmp_path,
        "ffuf",
        "printf '%s\\n' 'http://127.0.0.1/admin [Status: 200, Size: 42, Words: 2, Lines: 3, Duration: 1ms]'\n",
    )
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ.get('PATH', '')}")
    _, result = platform.run_agent(
        "web_security",
        f"{lab_server}/",
        options={"active": True, "ffuf": True, "max_paths": 1, "delay": 0},
    )
    assert result.status == "completed", result.errors
    checks = result.data["module_result"]["data"]["checks"]
    assert checks["ffuf"]["match_count"] == 1
    assert any("ffuf discovered" in f.title for f in result.new_findings)
