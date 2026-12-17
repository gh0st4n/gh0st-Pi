"""Agent integration with the shared gh0st-Pi Task Router.

A tiny local HTTP server stands in for gh0st-router. The tests prove that
agents send requests to the shared endpoint, name a router category, honor
local-only and keep working when the router is unreachable.
"""

import json
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from core.bootstrap import build_platform


class FakeRouter:
    def __init__(self):
        self.requests = []
        self.content = "ringkasan ai"
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                payload = json.loads(raw.decode("utf-8")) if raw else {}
                outer.requests.append(payload)
                body = json.dumps({
                    "id": "chatcmpl-test",
                    "object": "chat.completion",
                    "model": "local-model",
                    "choices": [{
                        "index": 0,
                        "message": {"role": "assistant", "content": outer.content},
                        "finish_reason": "stop",
                    }],
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("X-Gh0st-Tier", "local")
                self.send_header("X-Gh0st-Provider", "llama-cpp")
                self.send_header("X-Gh0st-Category", str(payload.get("category") or ""))
                self.end_headers()
                self.wfile.write(body)

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


@pytest.fixture
def fake_router():
    router = FakeRouter()
    yield router
    router.close()


def test_web_agent_ai_analysis_uses_shared_router(settings, lab_server, fake_router):
    platform = build_platform(replace(settings, router_endpoint=fake_router.url))
    _, result = platform.run_agent(
        "web_security", f"{lab_server}/", options={"ai": True}
    )
    assert result.status == "completed"
    analysis = result.data["ai_analysis"]
    assert analysis["available"] is True
    assert analysis["content"] == "ringkasan ai"
    assert analysis["category"] == "web_security"
    assert analysis["tier"] == "local"
    assert analysis["provider"] == "llama-cpp"

    payload = fake_router.requests[0]
    assert payload["model"] == "gh0st-auto"
    assert payload["category"] == "web_security"
    assert payload["messages"][0]["role"] == "system"
    assert "Permissive CORS policy" in payload["messages"][-1]["content"]


def test_ai_local_only_uses_local_model(settings, lab_server, fake_router):
    platform = build_platform(replace(settings, router_endpoint=fake_router.url))
    _, result = platform.run_agent(
        "web_security",
        f"{lab_server}/",
        options={"ai": {"local_only": True, "max_tokens": 128}},
    )
    assert result.status == "completed"
    payload = fake_router.requests[0]
    assert payload["model"] == "gh0st-local"
    assert payload["max_tokens"] == 128


def test_ai_analysis_failure_keeps_agent_result(settings, lab_server):
    platform = build_platform(
        replace(settings, router_endpoint="http://127.0.0.1:1/v1")
    )
    context, result = platform.run_agent(
        "web_security",
        f"{lab_server}/",
        options={"ai": {"timeout": 2}},
    )
    assert result.status == "completed"
    analysis = result.data["ai_analysis"]
    assert analysis["available"] is False
    assert "unavailable" in analysis["error"].lower()
    assert any("AI analysis skipped" in note for note in context.notes)


def test_no_ai_option_makes_no_router_call(settings, lab_server, fake_router):
    platform = build_platform(replace(settings, router_endpoint=fake_router.url))
    _, result = platform.run_agent("web_security", f"{lab_server}/")
    assert result.status == "completed"
    assert "ai_analysis" not in result.data
    assert fake_router.requests == []
