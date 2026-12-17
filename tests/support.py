"""Test helpers: fake OpenAI-compatible providers and temporary config."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional


class FakeProvider:
    """Tiny OpenAI-compatible HTTP server for router tests."""

    def __init__(
        self,
        models: Optional[List[str]] = None,
        *,
        content: str = "jawaban lokal",
        tool_calls: Optional[List[Dict[str, Any]]] = None,
        fail_chat_times: int = 0,
        models_status: int = 500,
        chat_status: int = 500,
        models_404: bool = False,
        chat_delay: float = 0.0,
    ) -> None:
        self.models = list(models or ["local-model"])
        self.content = content
        self.tool_calls = tool_calls
        self.fail_chat_times = fail_chat_times
        self.models_status = models_status
        self.chat_status = chat_status
        self.models_404 = models_404
        self.chat_delay = chat_delay
        self.requests: List[tuple] = []
        self.chat_payloads: List[Dict[str, Any]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:  # noqa: D401
                return

            def _json(self, code: int, body: Dict[str, Any]) -> None:
                raw = json.dumps(body).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:  # noqa: N802
                outer.requests.append(("GET", self.path))
                if self.path.endswith("/models"):
                    if outer.models_404:
                        return self._json(404, {"error": "not found"})
                    return self._json(200, {"data": [{"id": m} for m in outer.models]})
                return self._json(404, {"error": "not found"})

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except ValueError:
                    payload = {}
                outer.requests.append(("POST", self.path))
                outer.chat_payloads.append(payload)
                if outer.chat_delay:
                    time.sleep(outer.chat_delay)
                if outer.fail_chat_times > 0:
                    outer.fail_chat_times -= 1
                    return self._json(outer.chat_status, {"error": "upstream fail"})
                if self.path.endswith("/chat/completions"):
                    if outer.tool_calls:
                        message: Dict[str, Any] = {
                            "role": "assistant", "content": None,
                            "tool_calls": outer.tool_calls,
                        }
                    else:
                        message = {"content": outer.content}
                    return self._json(200, {
                        "choices": [{"message": message}],
                        "usage": {"total_tokens": 7},
                    })
                return self._json(404, {"error": "not found"})

        self._closed = False
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    @property
    def chat_calls(self) -> int:
        return sum(1 for method, path in self.requests if method == "POST" and path.endswith("/chat/completions"))

    @property
    def all_calls(self) -> int:
        return len(self.requests)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.server.shutdown()
        self.server.server_close()


def write_config(
    base: Path,
    *,
    local_models: Optional[List[Dict[str, Any]]] = None,
    cloud_models: Optional[List[Dict[str, Any]]] = None,
    local_providers: Optional[List[Dict[str, Any]]] = None,
    cloud_providers: Optional[List[Dict[str, Any]]] = None,
    local_transport: str = "direct",
    cloud_transport: str = "omniroute",
    local_enabled: bool = True,
    cloud_enabled: bool = True,
    fallback_policy: str = "same-tier",
    local_only_categories: Optional[List[str]] = None,
    privacy_mode: str = "automatic",
    sensitive_detection: bool = True,
    retry_per_provider: int = 0,
    retry_delay_seconds: float = 0,
    max_provider_attempts: int = 3,
    cloud_model: str = "cloud-default",
    local_only_context_min: int = 32768,
) -> Path:
    """Write routing.yaml and models.yaml under base, return config dir."""
    import yaml

    (base / "routing").mkdir(parents=True, exist_ok=True)
    (base / "ai").mkdir(parents=True, exist_ok=True)

    if local_models is None:
        local_models = [{
            "id": "local-a.gguf", "file": "local-a.gguf",
            "capabilities": ["chat", "hard_coding", "soft_coding", "web_security"],
            "context": 16384, "default": True,
        }]
    if cloud_models is None:
        cloud_models = [{
            "id": "cloud-default",
            "capabilities": ["chat", "hard_coding", "long_context", "web_security"],
            "context": 128000,
        }]
    if local_providers is None:
        local_providers = [{"name": "local-a", "endpoint": "http://127.0.0.1:1/v1",
                            "model": "auto", "api_key_env": "LLAMA_API_KEY"}]
    if cloud_providers is None:
        cloud_providers = [{"name": "cloud-a", "endpoint": "http://127.0.0.1:1/v1",
                            "model": "cloud-default", "api_key_env": "OMNIROUTE_API_KEY"}]

    local_models_doc = []
    for index, model in enumerate(local_models):
        entry = dict(model)
        entry.setdefault("tier", "local")
        entry.setdefault("context", 16384)
        entry.setdefault("capabilities", ["chat"])
        local_models_doc.append(entry)
    cloud_models_doc = []
    for model in cloud_models:
        entry = dict(model)
        entry.setdefault("tier", "cloud")
        entry.setdefault("context", 128000)
        entry.setdefault("capabilities", ["chat", "long_context"])
        cloud_models_doc.append(entry)

    policy = {
        "routing": {
            "strategy": "automatic",
            "priority": "local",
            "fallback": {
                "policy": fallback_policy,
                "max_provider_attempts": max_provider_attempts,
                "retry_per_provider": retry_per_provider,
                "retry_delay_seconds": retry_delay_seconds,
                "timeout_seconds": 10,
            },
            "tiers": {
                "local": {"enabled": local_enabled, "transport": local_transport},
                "cloud": {"enabled": cloud_enabled, "transport": cloud_transport,
                          "model": cloud_model},
            },
            "privacy": {
                "mode": privacy_mode,
                "local_only_categories": list(local_only_categories or []),
                "sensitive_detection": sensitive_detection,
            },
            "categories": {
                "general_chat": {"capabilities": ["chat"]},
                "hard_coding": {"capabilities": ["hard_coding"]},
                "soft_coding": {"capabilities": ["soft_coding"]},
                "web_security": {"capabilities": ["web_security"]},
                "long_context_analysis": {"capabilities": ["long_context"],
                                          "min_context": local_only_context_min},
            },
            "classification": {
                "long_context_analysis": ["entire repository"],
                "hard_coding": ["sanitizer", "pointer"],
                "soft_coding": ["shell script", "html"],
                "web_security": ["xss", "sqli"],
            },
        },
        "providers": {
            "local": {local_transport: local_providers},
            "cloud": {cloud_transport: cloud_providers},
        },
    }
    (base / "routing" / "routing.yaml").write_text(
        yaml.safe_dump(policy, sort_keys=False), encoding="utf-8"
    )
    (base / "ai" / "models.yaml").write_text(
        yaml.safe_dump({"version": 1, "models": local_models_doc,
                        "cloud_models": cloud_models_doc}, sort_keys=False),
        encoding="utf-8",
    )
    return base


def provider_entry(name: str, endpoint: str, model: str = "auto", **extra: Any) -> Dict[str, Any]:
    entry = {"name": name, "endpoint": endpoint, "model": model}
    entry.update(extra)
    return entry
