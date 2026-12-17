import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from core.exceptions import RouterError, ValidationError
from services.shared_router import SharedRouter


class FakeRouter:
    def __init__(self):
        self.requests = []
        self.fail = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except ValueError:
                    payload = {}
                outer.requests.append(payload)
                if outer.fail:
                    body = json.dumps({
                        "error": {"message": "upstream down", "type": "tier_unavailable"}
                    }).encode("utf-8")
                    self.send_response(502)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                body = json.dumps({
                    "id": "chatcmpl-test",
                    "object": "chat.completion",
                    "model": "local-model",
                    "choices": [{
                        "index": 0,
                        "message": {"role": "assistant", "content": "ringkasan ai"},
                        "finish_reason": "stop",
                    }],
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("X-Gh0st-Tier", "local")
                self.send_header("X-Gh0st-Provider", "llama-cpp")
                self.send_header("X-Gh0st-Category", str(payload.get("category") or "general_chat"))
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


def test_complete_sends_model_category_and_parses_reply(fake_router):
    client = SharedRouter(fake_router.url)
    reply = client.complete(
        system="system prompt",
        user="evidence json",
        category="web_security",
        temperature=0.1,
        max_tokens=256,
    )
    assert reply.content == "ringkasan ai"
    assert reply.tier == "local"
    assert reply.provider == "llama-cpp"
    assert reply.category == "web_security"
    payload = fake_router.requests[0]
    assert payload["model"] == "gh0st-auto"
    assert payload["category"] == "web_security"
    assert payload["stream"] is False
    assert payload["temperature"] == 0.1
    assert payload["max_tokens"] == 256
    assert payload["messages"][0] == {"role": "system", "content": "system prompt"}
    assert payload["messages"][1] == {"role": "user", "content": "evidence json"}


def test_local_only_uses_local_model(fake_router):
    client = SharedRouter(fake_router.url)
    client.complete(user="evidence", local_only=True)
    assert fake_router.requests[0]["model"] == "gh0st-local"


def test_http_error_reports_router_message(fake_router):
    fake_router.fail = True
    client = SharedRouter(fake_router.url)
    with pytest.raises(RouterError) as excinfo:
        client.complete(user="evidence")
    message = str(excinfo.value)
    assert "502" in message
    assert "upstream down" in message


def test_unavailable_endpoint_reports_clear_error():
    client = SharedRouter("http://127.0.0.1:1/v1", timeout=2)
    with pytest.raises(RouterError) as excinfo:
        client.complete(user="evidence")
    message = str(excinfo.value)
    assert "unavailable" in message
    assert "gh0st-ai routing serve" in message


def test_remote_endpoint_is_rejected_without_opt_in():
    with pytest.raises(RouterError) as excinfo:
        SharedRouter("http://gateway.example.com/v1")
    assert "localhost" in str(excinfo.value)
    # Explicit opt-in is allowed for a deliberate remote setup.
    assert SharedRouter("http://gateway.example.com/v1", allow_remote=True)


def test_empty_prompt_is_rejected(fake_router):
    client = SharedRouter(fake_router.url)
    with pytest.raises(ValidationError):
        client.complete(user="   ")
    assert fake_router.requests == []
