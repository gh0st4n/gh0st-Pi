from mcp_layer.tools.platform_tools import register_platform_tools


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(function):
            self.tools[function.__name__] = function
            return function

        return decorator


class FakeClient:
    def __init__(self):
        self.calls = []

    def health(self):
        return {"status": "healthy"}

    def info(self):
        return {"tools": []}

    def run_agent(self, agent, target="", *, options=None, approval_token=None):
        self.calls.append((agent, target, options, approval_token))
        return {"run_id": "abc", "agent": agent}

    def browser(self):
        return {"engine": "firefox", "operations": []}

    def browser_operation(self, operation, params=None, *, target="", approvals=None,
                          approval_token=None):
        self.calls.append((operation, params, target, approvals, approval_token))
        return {"operation": operation, "success": True, "status": "ok"}

    def get_run(self, run_id):
        return {"run_id": run_id}

    def get_report(self, run_id, fmt="markdown"):
        return {"run_id": run_id, "format": fmt}


def test_all_tools_register():
    mcp = FakeMCP()
    register_platform_tools(mcp, FakeClient())
    assert set(mcp.tools) == {
        "hexstrike_health",
        "hexstrike_tools",
        "run_security_agent",
        "analyze_binary",
        "assess_web_target",
        "assess_api_target",
        "run_bug_bounty_workflow",
        "browser_control",
        "get_security_run",
        "generate_security_report",
    }


def test_run_agent_validates_options_json():
    mcp = FakeMCP()
    client = FakeClient()
    register_platform_tools(mcp, client)
    result = mcp.tools["run_security_agent"]("recon", "127.0.0.1", "not json")
    assert result["success"] is False
    assert client.calls == []


def test_run_agent_passes_approval_token():
    mcp = FakeMCP()
    client = FakeClient()
    register_platform_tools(mcp, client)
    result = mcp.tools["run_security_agent"](
        "web_security", "http://127.0.0.1", '{"active": true}', "tok"
    )
    assert result["agent"] == "web_security"
    assert client.calls[0][3] == "tok"
    assert client.calls[0][2] == {"active": True}


def test_browser_control_normalises_operation_and_params():
    mcp = FakeMCP()
    client = FakeClient()
    register_platform_tools(mcp, client)
    result = mcp.tools["browser_control"](
        "start", '{"headless": true}', "http://127.0.0.1", "active_testing", "tok"
    )
    assert result["operation"] == "browser_start"
    assert client.calls[0][0] == "browser_start"
    assert client.calls[0][1] == {"headless": True}
    assert client.calls[0][3] == ["active_testing"]
    assert client.calls[0][4] == "tok"


def test_browser_control_validates_params_json():
    mcp = FakeMCP()
    client = FakeClient()
    register_platform_tools(mcp, client)
    result = mcp.tools["browser_control"]("browser_check", "[1, 2]")
    assert result["success"] is False
    assert client.calls == []


def test_run_agent_ai_flag_sets_option():
    mcp = FakeMCP()
    client = FakeClient()
    register_platform_tools(mcp, client)
    mcp.tools["run_security_agent"]("web_security", "http://127.0.0.1", "", "", True)
    assert client.calls[0][2] == {"ai": True}


def test_bug_bounty_tool_requires_scope():
    mcp = FakeMCP()
    client = FakeClient()
    register_platform_tools(mcp, client)
    result = mcp.tools["run_bug_bounty_workflow"]("example.com", "{}")
    assert result["success"] is False
    assert client.calls == []
