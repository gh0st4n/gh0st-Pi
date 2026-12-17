"""Client for the shared gh0st-Pi Task Router.

HexStrike agents use this module instead of implementing their own routing.
Every request goes to the local gh0st-router HTTP endpoint, which applies the
single routing policy (local priority, same-tier fallback, local-only and the
sensitive-data guard). Requests outside localhost are rejected unless
GH0ST_ALLOW_REMOTE_ROUTER=1 is set.
"""

from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from core.exceptions import RouterError, ValidationError

AUTO_MODEL = "gh0st-auto"
LOCAL_MODEL = "gh0st-local"


def _is_loopback(endpoint: str) -> bool:
    host = (urlparse(endpoint).hostname or "").lower()
    return host in ("localhost", "::1") or host.startswith("127.")


@dataclass
class RouterReply:
    content: str
    model: str = ""
    tier: str = ""
    provider: str = ""
    category: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)


class SharedRouter:
    """Thin HTTP client for the gh0st-router OpenAI-compatible endpoint."""

    def __init__(
        self,
        endpoint: Optional[str] = None,
        *,
        timeout: int = 180,
        allow_remote: Optional[bool] = None,
    ) -> None:
        if endpoint:
            resolved = endpoint
        else:
            env_endpoint = os.environ.get("GH0ST_ROUTER_ENDPOINT")
            if env_endpoint:
                resolved = env_endpoint
            else:
                port = os.environ.get("GH0ST_ROUTER_PORT", "8090")
                resolved = f"http://127.0.0.1:{port}/v1"
        self.endpoint = resolved.rstrip("/")
        parsed = urlparse(self.endpoint)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise RouterError(f"Invalid shared Task Router endpoint: {self.endpoint}")
        remote_allowed = allow_remote if allow_remote is not None else (
            os.environ.get("GH0ST_ALLOW_REMOTE_ROUTER") == "1"
        )
        if not _is_loopback(self.endpoint) and not remote_allowed:
            raise RouterError(
                "The shared Task Router endpoint must be on localhost. "
                "Set GH0ST_ALLOW_REMOTE_ROUTER=1 only for a deliberate remote setup."
            )
        self.timeout = max(1, int(timeout))

    def complete(
        self,
        *,
        system: str = "",
        user: str = "",
        category: str = "",
        local_only: bool = False,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        timeout: Optional[int] = None,
    ) -> RouterReply:
        if not user or not user.strip():
            raise ValidationError("Shared Task Router request needs a non-empty prompt")
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": user})
        payload: Dict[str, Any] = {
            "model": LOCAL_MODEL if local_only else AUTO_MODEL,
            "messages": messages,
            "stream": False,
        }
        if category:
            payload["category"] = category
        if max_tokens is not None:
            payload["max_tokens"] = int(max_tokens)
        if temperature is not None:
            payload["temperature"] = float(temperature)

        url = f"{self.endpoint}/chat/completions"
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                raw = response.read(4 * 1024 * 1024).decode("utf-8", errors="replace")
                headers = response.headers
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                body = exc.read(4000).decode("utf-8", errors="replace")
                parsed = json.loads(body) if body.strip() else {}
                error = parsed.get("error") if isinstance(parsed, dict) else None
                if isinstance(error, dict):
                    detail = str(error.get("message") or "")
                elif error:
                    detail = str(error)
                else:
                    detail = body[:300]
            except Exception:
                detail = str(exc.reason)
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
            raise RouterError(
                f"Shared Task Router rejected the request (HTTP {exc.code}): "
                f"{detail or exc.reason}"
            ) from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise RouterError(
                f"Shared Task Router is unavailable at {self.endpoint}: {reason}. "
                "Start it with 'gh0st-ai routing serve' or the gh0st-router service."
            ) from None

        try:
            parsed = json.loads(raw) if raw.strip() else {}
        except ValueError:
            raise RouterError("Shared Task Router returned a non-JSON response") from None
        if not isinstance(parsed, dict):
            raise RouterError("Shared Task Router returned an unexpected response")

        content = ""
        choices = parsed.get("choices")
        if isinstance(choices, list) and choices:
            first = choices[0] if isinstance(choices[0], dict) else {}
            message = first.get("message") if isinstance(first.get("message"), dict) else {}
            raw_content = message.get("content")
            if isinstance(raw_content, str):
                content = raw_content
            elif isinstance(raw_content, list):
                content = "".join(
                    str(part.get("text") or "")
                    for part in raw_content
                    if isinstance(part, dict)
                )
        if not content.strip():
            raise RouterError("Shared Task Router response did not contain text content")
        return RouterReply(
            content=content.strip(),
            model=str(parsed.get("model") or ""),
            tier=str(headers.get("X-Gh0st-Tier") or ""),
            provider=str(headers.get("X-Gh0st-Provider") or ""),
            category=str(headers.get("X-Gh0st-Category") or category),
            raw=parsed,
        )
