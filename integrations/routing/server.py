"""OpenAI-compatible local HTTP endpoint for the shared Task Router.

Pi (and other OpenAI-compatible clients) can point at this endpoint so every
request goes through the same Task Router policy: local priority, same-tier
fallback, local-only and sensitive-data guard.

Default bind is 127.0.0.1. Remote bind requires GH0ST_ALLOW_REMOTE_ROUTER=1.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple

from integrations.common import ConfigError, resolve_paths
from .router import (
    NoTierError,
    RouteRequest,
    RoutingError,
    TaskRouter,
    TierUnavailableError,
)

AUTO_MODEL = "gh0st-auto"
LOCAL_MODEL = "gh0st-local"
CLOUD_MODEL = "gh0st-cloud"
VIRTUAL_MODELS = (AUTO_MODEL, LOCAL_MODEL, CLOUD_MODEL)

PASSTHROUGH_FIELDS = (
    "tools",
    "tool_choice",
    "parallel_tool_calls",
    "response_format",
    "stop",
    "top_p",
    "presence_penalty",
    "frequency_penalty",
    "seed",
    "n",
    "user",
    "logprobs",
    "top_logprobs",
    "reasoning_effort",
)


class RouterHTTPError(ValueError):
    """Invalid request or unsupported model."""


def _is_loopback_host(host: str) -> bool:
    value = (host or "").strip().lower()
    return value in ("localhost", "127.0.0.1", "::1") or value.startswith("127.")


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts)
    return ""


def _last_user_task(messages: List[Dict[str, Any]]) -> str:
    for message in reversed(messages):
        if isinstance(message, dict) and message.get("role") == "user":
            return _content_text(message.get("content"))
    for message in reversed(messages):
        if isinstance(message, dict):
            text = _content_text(message.get("content"))
            if text:
                return text
    return ""


def build_route_request(router: TaskRouter, payload: Dict[str, Any]) -> RouteRequest:
    if not isinstance(payload, dict):
        raise RouterHTTPError("body harus berupa object JSON")
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        raise RouterHTTPError("'messages' wajib berupa list yang tidak kosong")

    requested = str(payload.get("model") or AUTO_MODEL).strip()
    model_arg: Optional[str] = None
    tier: Optional[str] = None
    local_only = False
    if requested == AUTO_MODEL:
        pass
    elif requested == LOCAL_MODEL:
        local_only = True
    elif requested == CLOUD_MODEL:
        tier = "cloud"
    else:
        known_local = {m.id for m in router.config.models} | {m.file for m in router.config.models if m.file}
        known_cloud = {m.id for m in router.config.cloud_models}
        if requested in known_local or requested in known_cloud:
            model_arg = requested
        else:
            raise RouterHTTPError(
                f"Model '{requested}' tidak dikenal. Gunakan {AUTO_MODEL}, {LOCAL_MODEL}, "
                f"{CLOUD_MODEL}, atau ID model di registry."
            )

    max_tokens: Optional[int] = None
    raw_max = payload.get("max_tokens", payload.get("max_completion_tokens"))
    if raw_max is not None:
        if not isinstance(raw_max, int) or raw_max <= 0:
            raise RouterHTTPError("'max_tokens' harus integer > 0")
        max_tokens = raw_max

    temperature = payload.get("temperature")
    if temperature is not None:
        if not isinstance(temperature, (int, float)):
            raise RouterHTTPError("'temperature' harus angka")
        temperature = float(temperature)

    category = ""
    raw_category = payload.get("category")
    if raw_category is not None:
        if not isinstance(raw_category, str):
            raise RouterHTTPError("'category' harus string")
        category = raw_category.strip()
        if category and category not in router.config.categories:
            raise RouterHTTPError(
                f"Kategori '{category}' tidak dikenal. Pilihan: "
                + ", ".join(sorted(router.config.categories))
            )

    extra = {
        key: payload[key]
        for key in PASSTHROUGH_FIELDS
        if key in payload and payload[key] is not None
    }

    return RouteRequest(
        task=_last_user_task(messages),
        messages=messages,
        category=category,
        model=model_arg,
        tier=tier,
        local_only=local_only,
        temperature=temperature,
        max_tokens=max_tokens,
        extra=extra,
    )


def _completion_response(result: Any, request_id: str, created: int) -> Dict[str, Any]:
    raw = result.raw if isinstance(result.raw, dict) else {}
    choices = raw.get("choices")
    if not isinstance(choices, list) or not choices:
        choices = [{
            "index": 0,
            "message": {"role": "assistant", "content": result.content},
            "finish_reason": "stop",
        }]
    usage = raw.get("usage") if isinstance(raw.get("usage"), dict) else result.usage
    return {
        "id": str(raw.get("id") or f"chatcmpl-{request_id}"),
        "object": "chat.completion",
        "created": int(raw.get("created") or created),
        "model": result.model,
        "choices": choices,
        "usage": usage or {},
    }


def _stream_chunks(response: Dict[str, Any]) -> List[Dict[str, Any]]:
    choice = response["choices"][0] if response.get("choices") else {}
    message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
    finish = choice.get("finish_reason") or "stop"
    base = {
        "id": response["id"],
        "object": "chat.completion.chunk",
        "created": response["created"],
        "model": response["model"],
    }
    chunks: List[Dict[str, Any]] = []
    delta: Dict[str, Any] = {"role": "assistant"}
    content = message.get("content")
    if content is not None:
        delta["content"] = content
    tool_calls = message.get("tool_calls")
    if isinstance(tool_calls, list) and tool_calls:
        delta["tool_calls"] = [
            {
                "index": index,
                "id": item.get("id"),
                "type": item.get("type") or "function",
                "function": item.get("function") or {},
            }
            for index, item in enumerate(tool_calls)
            if isinstance(item, dict)
        ]
    if len(delta) > 1:
        chunks.append({
            **base,
            "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
        })
    final: Dict[str, Any] = {
        **base,
        "choices": [{"index": 0, "delta": {}, "finish_reason": finish}],
    }
    if response.get("usage"):
        final["usage"] = response["usage"]
    chunks.append(final)
    return chunks


class RouterHandler(BaseHTTPRequestHandler):
    server_version = "gh0st-router/1.0"
    protocol_version = "HTTP/1.1"

    @property
    def router(self) -> TaskRouter:
        return self.server.router  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Request lines can contain nothing sensitive, but keep the router quiet.
        return

    def _send_json(self, status: int, payload: Dict[str, Any],
                   headers: Optional[Dict[str, str]] = None) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(raw)

    def _send_error_json(self, status: int, message: str, error_type: str) -> None:
        self._send_json(status, {
            "error": {"message": message, "type": error_type, "code": error_type}
        })

    def _health_payload(self) -> Dict[str, Any]:
        router = self.router
        status = router.status()
        return {
            "status": "ok",
            "service": "gh0st-router",
            "strategy": status["strategy"],
            "priority": status["priority"],
            "tiers": {
                name: {
                    "enabled": spec["enabled"],
                    "transport": spec["transport"],
                    "providers": spec["providers"],
                }
                for name, spec in status["tiers"].items()
            },
        }

    def _model_cards(self) -> List[Dict[str, Any]]:
        router = self.router
        cards = [
            {"id": AUTO_MODEL, "object": "model", "created": 0, "owned_by": "gh0st-pi"},
            {"id": LOCAL_MODEL, "object": "model", "created": 0, "owned_by": "gh0st-pi"},
        ]
        if router.config.tier("cloud").get("enabled"):
            cards.append({"id": CLOUD_MODEL, "object": "model", "created": 0, "owned_by": "gh0st-pi"})
        return cards

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/health":
            self._send_json(200, self._health_payload())
            return
        if path == "/v1/models":
            self._send_json(200, {"object": "list", "data": self._model_cards()})
            return
        self._send_error_json(404, f"path tidak dikenal: {path}", "not_found")

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path != "/v1/chat/completions":
            self._send_error_json(404, f"path tidak dikenal: {path}", "not_found")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > 20 * 1024 * 1024:
            self._send_error_json(400, "body kosong atau terlalu besar", "invalid_request_error")
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8", errors="replace"))
        except (ValueError, OSError):
            self._send_error_json(400, "body bukan JSON yang valid", "invalid_request_error")
            return

        try:
            route_request = build_route_request(self.router, payload)
            result = self.router.complete(route_request)
        except RouterHTTPError as exc:
            self._send_error_json(400, str(exc), "invalid_request_error")
            return
        except NoTierError as exc:
            self._send_error_json(400, str(exc), "routing_policy_error")
            return
        except TierUnavailableError as exc:
            self._send_error_json(502, str(exc), "tier_unavailable")
            return
        except RoutingError as exc:
            self._send_error_json(502, str(exc), "routing_error")
            return
        except ConfigError as exc:
            self._send_error_json(500, str(exc), "config_error")
            return
        except Exception as exc:  # pragma: no cover - safety net
            self._send_error_json(500, f"router error: {exc}", "server_error")
            return

        created = int(time.time())
        response = _completion_response(result, uuid.uuid4().hex[:12], created)
        if payload.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            for chunk in _stream_chunks(response):
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode("utf-8"))
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            self.close_connection = True
            return
        self._send_json(200, response, {
            "X-Gh0st-Tier": result.tier,
            "X-Gh0st-Provider": result.provider,
            "X-Gh0st-Category": result.category,
            "X-Gh0st-Model": result.model,
        })


class RouterHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: Tuple[str, int], router: TaskRouter) -> None:
        super().__init__(address, RouterHandler)
        self.router = router


def create_server(router: TaskRouter, host: str = "127.0.0.1", port: int = 8090) -> RouterHTTPServer:
    if not _is_loopback_host(host) and os.environ.get("GH0ST_ALLOW_REMOTE_ROUTER") != "1":
        raise ConfigError(
            "Router hanya boleh bind ke localhost. Set GH0ST_ALLOW_REMOTE_ROUTER=1 "
            "bila bind remote memang disengaja."
        )
    return RouterHTTPServer((host, int(port)), router)


def run_server(router: Optional[TaskRouter] = None, host: str = "127.0.0.1",
               port: Optional[int] = None) -> int:
    router = router or TaskRouter()
    if port is None:
        port = int(resolve_paths().get("ROUTER_PORT", "8090"))
    server = create_server(router, host, port)
    actual_host, actual_port = server.server_address[:2]
    print(f"gh0st-router: OpenAI-compatible endpoint http://{actual_host}:{actual_port}/v1 "
          f"(exit: Ctrl+C)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
