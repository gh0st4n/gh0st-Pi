"""OpenAI-compatible router HTTP server tests."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from integrations.common import ConfigError
from integrations.routing import TaskRouter, load_routing_config
from integrations.routing.server import create_server
from tests.support import FakeProvider, provider_entry, write_config


class RouterServerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.usage_log = self.base / "usage.jsonl"
        self.local = FakeProvider(["local-a.gguf"], content="dari lokal")
        self.cloud = FakeProvider(["cloud-default"], content="dari cloud")
        self.addCleanup(self.local.close)
        self.addCleanup(self.cloud.close)
        write_config(
            self.base,
            local_providers=[provider_entry("local-a", self.local.url)],
            cloud_providers=[provider_entry("cloud-a", self.cloud.url, "cloud-default")],
        )
        self.router = TaskRouter(load_routing_config(self.base), usage_log=self.usage_log)
        self.server = create_server(self.router, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)

    def _stop_server(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def _request(self, method: str, path: str,
                 payload: Optional[Dict[str, Any]] = None) -> Tuple[int, Any]:
        url = f"http://127.0.0.1:{self.port}{path}"
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                body = response.read().decode("utf-8")
                ctype = response.headers.get("Content-Type", "")
                if "application/json" in ctype:
                    return response.status, json.loads(body)
                return response.status, body
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            try:
                return exc.code, json.loads(body)
            except ValueError:
                return exc.code, body

    def test_health_and_models(self) -> None:
        status, health = self._request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["service"], "gh0st-router")
        self.assertEqual(health["status"], "ok")
        status, models = self._request("GET", "/v1/models")
        self.assertEqual(status, 200)
        ids = [item["id"] for item in models["data"]]
        self.assertIn("gh0st-auto", ids)
        self.assertIn("gh0st-local", ids)
        self.assertIn("gh0st-cloud", ids)

    def test_chat_completion_prefers_local_and_passes_tools(self) -> None:
        status, body = self._request("POST", "/v1/chat/completions", {
            "model": "gh0st-auto",
            "messages": [{"role": "user", "content": "tulis shell script untuk backup"}],
            "max_tokens": 64,
            "temperature": 0.2,
            "tools": [{"type": "function", "function": {"name": "shell", "parameters": {}}}],
            "tool_choice": "auto",
        })
        self.assertEqual(status, 200, body)
        self.assertEqual(body["choices"][0]["message"]["content"], "dari lokal")
        self.assertEqual(self.cloud.all_calls, 0)
        self.assertEqual(self.local.chat_calls, 1)
        payload = self.local.chat_payloads[0]
        self.assertEqual(payload["max_tokens"], 64)
        self.assertAlmostEqual(payload["temperature"], 0.2)
        self.assertEqual(payload["tool_choice"], "auto")
        self.assertEqual(payload["tools"][0]["function"]["name"], "shell")
        self.assertIs(payload["stream"], False)

    def test_local_only_model_never_contacts_cloud(self) -> None:
        status, body = self._request("POST", "/v1/chat/completions", {
            "model": "gh0st-local",
            "messages": [{"role": "user", "content": "analisis entire repository"}],
        })
        self.assertGreaterEqual(status, 400)
        self.assertEqual(body["error"]["type"], "tier_unavailable")
        self.assertEqual(self.cloud.all_calls, 0)

    def test_sensitive_prompt_with_cloud_model_is_rejected(self) -> None:
        status, body = self._request("POST", "/v1/chat/completions", {
            "model": "gh0st-cloud",
            "messages": [{"role": "user", "content": "password=rahasia123 analisis seluruh repo"}],
        })
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["type"], "routing_policy_error")
        self.assertIn("sensitif", body["error"]["message"].lower())
        self.assertEqual(self.cloud.all_calls, 0)
        self.assertEqual(self.local.all_calls, 0)

    def test_streaming_returns_sse_chunks(self) -> None:
        status, body = self._request("POST", "/v1/chat/completions", {
            "model": "gh0st-auto",
            "messages": [{"role": "user", "content": "halo"}],
            "stream": True,
        })
        self.assertEqual(status, 200)
        self.assertIn('"object": "chat.completion.chunk"', body)
        self.assertIn("dari lokal", body)
        self.assertIn("data: [DONE]", body)

    def test_tool_call_response_is_passed_through(self) -> None:
        self.local.tool_calls = [{
            "id": "call_1", "type": "function",
            "function": {"name": "shell", "arguments": "{\"cmd\":\"ls\"}"},
        }]
        status, body = self._request("POST", "/v1/chat/completions", {
            "model": "gh0st-auto",
            "messages": [{"role": "user", "content": "tulis shell script"}],
            "tools": [{"type": "function", "function": {"name": "shell", "parameters": {}}}],
        })
        self.assertEqual(status, 200, body)
        message = body["choices"][0]["message"]
        self.assertIsNone(message["content"])
        self.assertEqual(message["tool_calls"][0]["function"]["name"], "shell")

        status, stream = self._request("POST", "/v1/chat/completions", {
            "model": "gh0st-auto",
            "messages": [{"role": "user", "content": "tulis shell script"}],
            "stream": True,
            "tools": [{"type": "function", "function": {"name": "shell", "parameters": {}}}],
        })
        self.assertEqual(status, 200)
        self.assertIn('"tool_calls"', stream)
        self.assertIn('"name": "shell"', stream)
        self.assertIn("data: [DONE]", stream)

    def test_upstream_failure_returns_clear_error(self) -> None:
        self.local.fail_chat_times = 5
        status, body = self._request("POST", "/v1/chat/completions", {
            "model": "gh0st-auto",
            "messages": [{"role": "user", "content": "tulis shell script"}],
        })
        self.assertEqual(status, 502)
        self.assertEqual(body["error"]["type"], "tier_unavailable")
        self.assertIn("local-a", body["error"]["message"])
        self.assertEqual(self.cloud.all_calls, 0)

    def test_unknown_model_and_bad_body_are_rejected(self) -> None:
        status, body = self._request("POST", "/v1/chat/completions", {
            "model": "tidak-ada",
            "messages": [{"role": "user", "content": "halo"}],
        })
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["type"], "invalid_request_error")
        status, body = self._request("POST", "/v1/chat/completions", {"model": "gh0st-auto"})
        self.assertEqual(status, 400)
        self.assertIn("messages", body["error"]["message"])

    def test_category_field_selects_task_category(self) -> None:
        status, body = self._request("POST", "/v1/chat/completions", {
            "model": "gh0st-auto",
            "category": "long_context_analysis",
            "messages": [{"role": "user", "content": "halo"}],
        })
        self.assertEqual(status, 200, body)
        self.assertEqual(body["choices"][0]["message"]["content"], "dari cloud")
        self.assertEqual(self.local.all_calls, 0)
        self.assertEqual(self.cloud.chat_calls, 1)

    def test_unknown_category_is_rejected(self) -> None:
        status, body = self._request("POST", "/v1/chat/completions", {
            "model": "gh0st-auto",
            "category": "tidak_ada",
            "messages": [{"role": "user", "content": "halo"}],
        })
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["type"], "invalid_request_error")

    def test_remote_bind_requires_explicit_opt_in(self) -> None:
        os.environ.pop("GH0ST_ALLOW_REMOTE_ROUTER", None)
        with self.assertRaises(ConfigError):
            create_server(self.router, "0.0.0.0", 0)


if __name__ == "__main__":
    unittest.main()
