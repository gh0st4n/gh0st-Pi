"""Shared gh0st-Pi Task Router.

Rules enforced in code:
- Local tier is preferred when a local model can satisfy the task.
- Cloud is selected only when local cannot satisfy the capability/context
  requirement and cloud is enabled by policy.
- Fallback happens only between providers of the selected tier. The other tier
  is never contacted after a failure.
- local-only mode and sensitive tasks never produce a cloud candidate.
"""

from __future__ import annotations

import json
import os
import re
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from integrations.common import ConfigError, append_jsonl, resolve_paths
from .config import ModelConfig, ProviderConfig, RoutingConfig, load_routing_config

REDACT_ENVS = (
    "OMNIROUTE_API_KEY",
    "GH0ST_CLOUD_API_KEY",
    "LLAMA_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
)

# Conservative credential patterns. A match forces the request to the local
# tier when privacy.sensitive_detection is enabled (default).
SENSITIVE_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(
        r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|"
        r"auth[_-]?token|client[_-]?secret)\b\s*[:=]\s*\S+"
    ),
    re.compile(r"(?i)\bAuthorization\s*:\s*Bearer\s+\S+"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
)


class RoutingError(RuntimeError):
    """Base error for router failures."""


class NoTierError(RoutingError):
    """No tier can satisfy the request under the current policy."""


class TierUnavailableError(RoutingError):
    """The selected tier failed. The router does not move to another tier."""

    def __init__(self, message: str, *, tier: str = "", errors: Optional[List[str]] = None) -> None:
        super().__init__(message)
        self.tier = tier
        self.errors = errors or []


class ProviderError(RoutingError):
    """One provider failed. The router may try the next provider in the tier."""

    def __init__(self, message: str, *, status: Optional[int] = None,
                 retryable: bool = False) -> None:
        super().__init__(message)
        self.status = status
        self.retryable = retryable


@dataclass
class RouteRequest:
    task: str
    messages: Optional[List[Dict[str, Any]]] = None
    category: str = ""
    model: Optional[str] = None
    tier: Optional[str] = None
    local_only: bool = False
    context_tokens: int = 0
    requires: List[str] = field(default_factory=list)
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    timeout: Optional[int] = None
    # Extra OpenAI-compatible fields forwarded to the provider (tools, etc.).
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RoutePlan:
    category: str
    tier: str
    local_only: bool
    capabilities: List[str]
    context_tokens: int
    reason: str
    providers: List[str] = field(default_factory=list)
    sensitive: bool = False


@dataclass
class RouteResult:
    tier: str
    category: str
    provider: str
    model: str
    content: str
    usage: Dict[str, Any]
    attempts: int
    latency_ms: int
    plan: RoutePlan
    raw: Dict[str, Any] = field(default_factory=dict)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class TaskRouter:
    """Single router shared by Pi, HexStrike, Browser Agent and the CLI."""

    def __init__(
        self,
        config: Optional[RoutingConfig] = None,
        *,
        config_dir: Optional[Path] = None,
        usage_log: Optional[Path] = None,
    ) -> None:
        self.config = config or load_routing_config(config_dir)
        env_log = os.environ.get("GH0ST_ROUTER_LOG")
        if usage_log is not None:
            self.usage_log = Path(usage_log)
        elif env_log:
            self.usage_log = Path(env_log)
        else:
            self.usage_log = Path(resolve_paths()["GH0ST_STATE"]) / "router-usage.jsonl"
        # Ensure required sections exist even when a test builds RoutingConfig directly.
        self.policy = self.config.policy["routing"]

    # -- classification ---------------------------------------------------
    def classify(self, task: str) -> str:
        text = (task or "").strip().lower()
        if not text:
            return "general_chat"
        for category, keywords in self.config.classification.items():
            if category not in self.config.categories:
                continue
            for keyword in keywords:
                word = str(keyword).strip().lower()
                if word and word in text:
                    return category
        return "general_chat"

    # -- policy -----------------------------------------------------------
    def _requirements(self, category: str, request: RouteRequest) -> Tuple[Set[str], int]:
        spec = self.config.categories.get(category)
        if spec is None:
            raise RoutingError(f"Kategori tidak dikenal: {category}")
        caps = set(str(item) for item in (spec.get("capabilities") or []))
        caps.update(str(item) for item in (request.requires or []))
        context = max(int(spec.get("min_context", 0) or 0), int(request.context_tokens or 0))
        return caps, context

    @staticmethod
    def _model_matches(model: ModelConfig, requested: str) -> bool:
        return bool(requested) and requested in {model.id, model.file}

    @staticmethod
    def _model_satisfies(model: ModelConfig, caps: Set[str], context: int) -> bool:
        return caps.issubset(set(model.capabilities)) and model.context >= context

    def _local_can_satisfy(self, caps: Set[str], context: int, requested: str) -> bool:
        candidates = [m for m in self.config.models if m.tier == "local"]
        if requested:
            matching = [m for m in candidates if self._model_matches(m, requested)]
            if not matching:
                return False
            return any(self._model_satisfies(m, caps, context) for m in matching)
        return any(
            not m.manual_only and self._model_satisfies(m, caps, context)
            for m in candidates
        )

    def _cloud_can_satisfy(self, caps: Set[str], context: int, requested: str) -> bool:
        candidates = [m for m in self.config.cloud_models if m.tier == "cloud"]
        if requested:
            matching = [m for m in candidates if m.id == requested]
            if matching:
                return any(self._model_satisfies(m, caps, context) for m in matching)
            # A requested local model id does not force cloud.
            if any(self._model_matches(m, requested) for m in self.config.models):
                return False
        if not candidates:
            # Cloud tier without a model registry entry: allow configured provider model.
            return bool(self.config.tier("cloud").get("model")) or any(
                p.model and p.model != "auto"
                for group in self.config.providers.get("cloud", {}).values()
                for p in group
            )
        return any(self._model_satisfies(m, caps, context) for m in candidates)

    def _sensitive_text(self, request: RouteRequest) -> str:
        parts = [request.task or ""]
        for message in request.messages or []:
            if not isinstance(message, dict):
                continue
            content = message.get("content")
            if isinstance(content, str):
                parts.append(content)
            elif isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and isinstance(part.get("text"), str):
                        parts.append(part["text"])
        return "\n".join(parts)

    def _contains_sensitive(self, request: RouteRequest) -> bool:
        privacy = self.policy.get("privacy") or {}
        if privacy.get("sensitive_detection") is False:
            return False
        text = self._sensitive_text(request)
        return any(pattern.search(text) for pattern in SENSITIVE_PATTERNS)

    def _local_gap(self, caps: Set[str], context: int) -> str:
        local = [m for m in self.config.models if m.tier == "local" and not m.manual_only]
        cap_union: Set[str] = set()
        max_context = 0
        for model in local:
            cap_union.update(model.capabilities)
            max_context = max(max_context, model.context)
        missing = sorted(caps - cap_union)
        reasons = []
        if missing:
            reasons.append("capability tidak tersedia: " + ", ".join(missing))
        if context > max_context:
            reasons.append(f"context {context} > maksimum lokal {max_context}")
        return "; ".join(reasons) or "tidak ada model lokal yang cocok"

    def _provider_names(self, tier: str) -> List[str]:
        limit = int(self.policy.get("fallback", {}).get("max_provider_attempts", 3))
        return [p.name for p in self.config.providers_for(tier)[:limit]]

    def choose_plan(self, request: RouteRequest) -> RoutePlan:
        category = request.category or self.classify(request.task)
        if category not in self.config.categories:
            raise RoutingError(
                f"Kategori '{category}' tidak dikenal. Pilihan: "
                + ", ".join(sorted(self.config.categories))
            )
        if request.tier and request.tier not in ("local", "cloud"):
            raise RoutingError("tier harus 'local' atau 'cloud'")

        caps, context = self._requirements(category, request)
        privacy = self.policy.get("privacy") or {}
        sensitive = self._contains_sensitive(request)
        local_only = (
            bool(request.local_only)
            or sensitive
            or privacy.get("mode") == "local-only"
            or category in (privacy.get("local_only_categories") or [])
        )
        tiers = self.policy["tiers"]
        local_enabled = bool(tiers["local"].get("enabled"))
        cloud_enabled = bool(tiers["cloud"].get("enabled"))
        requested_model = (request.model or "").strip()

        def _plan(tier: str, reason: str) -> RoutePlan:
            return RoutePlan(
                category=category,
                tier=tier,
                local_only=local_only,
                capabilities=sorted(caps),
                context_tokens=context,
                reason=reason,
                providers=self._provider_names(tier),
                sensitive=sensitive,
            )

        if local_only and request.tier == "cloud":
            if sensitive:
                raise NoTierError(
                    "Data sensitif terdeteksi; request ke tier cloud ditolak otomatis. "
                    "Hapus data sensitif dari prompt atau matikan privacy.sensitive_detection."
                )
            raise NoTierError(
                "Mode local-only melarang tier cloud. Request tidak dikirim ke cloud."
            )
        if request.tier:
            if request.tier == "cloud":
                if not cloud_enabled:
                    raise NoTierError("Tier cloud dinonaktifkan oleh konfigurasi.")
                return _plan("cloud", "tier cloud diminta secara eksplisit")
            if not local_enabled:
                raise NoTierError("Tier local dinonaktifkan oleh konfigurasi.")
            return _plan("local", "tier local diminta secara eksplisit")

        if local_only:
            if not local_enabled:
                raise NoTierError("Mode local-only aktif tetapi tier local dinonaktifkan.")
            if sensitive:
                return _plan(
                    "local",
                    "data sensitif terdeteksi: request dikunci ke lokal (cloud tidak dipakai)",
                )
            return _plan("local", "kebijakan local-only: cloud tidak boleh dipakai")

        # A specified model from one registry decides the tier when possible.
        requested_is_local = bool(requested_model) and any(
            self._model_matches(m, requested_model) for m in self.config.models
        )
        requested_is_cloud = bool(requested_model) and any(
            m.id == requested_model for m in self.config.cloud_models
        )

        if requested_is_cloud:
            if not cloud_enabled:
                raise NoTierError(
                    f"Model '{requested_model}' ada di tier cloud, tetapi tier cloud dinonaktifkan."
                )
            if not self._cloud_can_satisfy(caps, context, requested_model):
                raise NoTierError(
                    f"Model cloud '{requested_model}' tidak memenuhi kebutuhan: "
                    f"capability {', '.join(sorted(caps)) or '-'}, context {context}."
                )
            return _plan("cloud", f"model cloud '{requested_model}' diminta secara eksplisit")

        local_ok = local_enabled and self._local_can_satisfy(caps, context, requested_model)
        if local_ok:
            reason = "prioritas lokal: model lokal memenuhi kebutuhan"
            if requested_is_local:
                reason = f"model lokal '{requested_model}' diminta dan memenuhi kebutuhan"
            return _plan("local", reason)

        if not local_enabled and not requested_model:
            # Local disabled by policy; cloud may be used from the start.
            if cloud_enabled and self._cloud_can_satisfy(caps, context, ""):
                return _plan("cloud", "tier local dinonaktifkan; cloud dipilih sesuai kebijakan")
            raise NoTierError("Tier local dan cloud tidak dapat memenuhi request.")

        gap = self._local_gap(caps, context) if not requested_model else (
            f"model lokal '{requested_model}' tidak memenuhi kebutuhan"
        )
        if cloud_enabled and self._cloud_can_satisfy(caps, context, requested_model):
            return _plan("cloud", f"local tidak memenuhi ({gap}); cloud dipilih sejak awal")
        raise NoTierError(
            f"Tidak ada tier yang memenuhi request ({gap}) dan cloud tidak tersedia/diizinkan."
        )

    def explain(self, request: RouteRequest) -> Dict[str, Any]:
        plan = self.choose_plan(request)
        providers = self.config.providers_for(plan.tier)
        return {
            "category": plan.category,
            "tier": plan.tier,
            "local_only": plan.local_only,
            "sensitive": plan.sensitive,
            "capabilities": plan.capabilities,
            "context_tokens": plan.context_tokens,
            "reason": plan.reason,
            "providers": [
                {
                    "name": provider.name,
                    "transport": provider.transport,
                    "endpoint": provider.endpoint or "(belum dikonfigurasi)",
                    "model": provider.model,
                }
                for provider in providers
            ],
        }

    def status(self) -> Dict[str, Any]:
        tiers = self.policy["tiers"]
        return {
            "strategy": self.policy.get("strategy"),
            "priority": self.policy.get("priority"),
            "fallback": self.policy.get("fallback"),
            "privacy": self.policy.get("privacy"),
            "tiers": {
                name: {
                    "enabled": bool(tiers[name].get("enabled")),
                    "transport": tiers[name].get("transport"),
                    "providers": [p.name for p in self.config.providers_for(name)],
                }
                for name in ("local", "cloud")
            },
            "models_local": [
                {"id": m.id, "context": m.context, "capabilities": m.capabilities,
                 "manual_only": m.manual_only, "default": m.default}
                for m in self.config.models
            ],
            "models_cloud": [
                {"id": m.id, "context": m.context, "capabilities": m.capabilities}
                for m in self.config.cloud_models
            ],
            "usage_log": str(self.usage_log),
        }

    # -- transport --------------------------------------------------------
    def _headers(self, provider: ProviderConfig) -> Dict[str, str]:
        headers = {"Accept": "application/json"}
        if provider.api_key_env:
            key = os.environ.get(provider.api_key_env)
            if key:
                headers["Authorization"] = f"Bearer {key}"
        return headers

    def _redact(self, text: str, provider: Optional[ProviderConfig] = None) -> str:
        result = str(text)
        names = set(REDACT_ENVS)
        if provider and provider.api_key_env:
            names.add(provider.api_key_env)
        for name in names:
            value = os.environ.get(name)
            if value and len(value) >= 4:
                result = result.replace(value, "***")
        return result

    def _request_json(
        self,
        provider: ProviderConfig,
        method: str,
        path: str,
        *,
        payload: Optional[Dict[str, Any]] = None,
        timeout: int = 10,
    ) -> Dict[str, Any]:
        if not provider.endpoint:
            raise ProviderError(f"{provider.name}: endpoint belum dikonfigurasi")
        url = f"{provider.endpoint}{path}"
        headers = self._headers(provider)
        data: Optional[bytes] = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=max(1, int(timeout))) as response:
                raw = response.read(10 * 1024 * 1024).decode("utf-8", errors="replace")
                status = getattr(response, "status", 200)
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read(2000).decode("utf-8", errors="replace")
            except Exception:
                body = ""
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
            detail = self._redact(body[:300].replace("\n", " ") if body else str(exc.reason), provider)
            hint = ""
            if exc.code in (401, 403) and provider.api_key_env:
                if not os.environ.get(provider.api_key_env):
                    hint = f" (set env {provider.api_key_env} bila provider butuh key)"
            transient = exc.code in (408, 425, 429, 500, 502, 503, 504)
            raise ProviderError(
                f"{provider.name}: HTTP {exc.code}: {detail}{hint}", status=exc.code,
                retryable=transient,
            ) from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise ProviderError(
                f"{provider.name}: endpoint tidak tersedia ({self._redact(str(reason), provider)})",
                retryable=True,
            ) from None
        try:
            parsed = json.loads(raw) if raw.strip() else {}
        except ValueError:
            raise ProviderError(f"{provider.name}: respons bukan JSON") from None
        if not isinstance(parsed, dict):
            raise ProviderError(f"{provider.name}: format respons tidak dikenal")
        if status >= 400:
            raise ProviderError(f"{provider.name}: HTTP {status}", status=status)
        return parsed

    def _discover_models(self, provider: ProviderConfig, timeout: int, *, required: bool) -> List[str]:
        try:
            data = self._request_json(provider, "GET", "/models", timeout=min(max(timeout, 1), 5))
        except ProviderError as exc:
            if not required and exc.status in (404, 405):
                return []
            raise
        items = data.get("data")
        if items is None:
            items = data.get("models")
        if not isinstance(items, list):
            if required:
                raise ProviderError(f"{provider.name}: /models tidak mengembalikan daftar model")
            return []
        ids: List[str] = []
        for item in items:
            if isinstance(item, dict):
                model_id = item.get("id") or item.get("name") or item.get("model")
            else:
                model_id = item
            if model_id:
                ids.append(str(model_id))
        return ids

    def probe_provider(self, provider: ProviderConfig, *, timeout: int = 10,
                       required: bool = False) -> List[str]:
        """Public provider availability probe used by the CLI."""
        return self._discover_models(provider, timeout, required=required)

    def _select_model(
        self,
        provider: ProviderConfig,
        plan: RoutePlan,
        request: RouteRequest,
        discovered: List[str],
    ) -> str:
        requested = (request.model or "").strip()
        if plan.tier == "cloud":
            if requested:
                return requested
            tier_model = self.config.tier("cloud").get("model")
            if tier_model:
                return str(tier_model)
            if provider.model and provider.model != "auto":
                return provider.model
            if discovered:
                return discovered[0]
            raise ProviderError(f"{provider.name}: model cloud tidak dikonfigurasi")

        if not discovered:
            raise ProviderError(f"{provider.name}: endpoint tidak melaporkan model di /models")
        if requested:
            if requested in discovered:
                return requested
            raise ProviderError(
                f"{provider.name}: model '{requested}' tidak tersedia (tersedia: {', '.join(discovered[:5])})"
            )
        if provider.model and provider.model != "auto":
            if provider.model in discovered:
                return provider.model
            raise ProviderError(
                f"{provider.name}: model '{provider.model}' tidak tersedia di endpoint"
            )

        caps = set(plan.capabilities)
        context = plan.context_tokens
        matches: List[Tuple[int, int, str]] = []
        for index, model in enumerate(self.config.models):
            if model.tier != "local" or model.manual_only:
                continue
            if not self._model_satisfies(model, caps, context):
                continue
            actual = None
            if model.id in discovered:
                actual = model.id
            elif model.file and model.file in discovered:
                actual = model.file
            if not actual:
                continue
            score = index
            if plan.category in model.preferred_for:
                score -= 1000
            if model.default:
                score -= 10
            matches.append((score, index, actual))
        if matches:
            matches.sort(key=lambda item: (item[0], item[1]))
            return matches[0][2]
        if caps.issubset({"chat"}) and plan.category == "general_chat":
            return discovered[0]
        raise ProviderError(
            f"{provider.name}: tidak ada model lokal yang memenuhi kebutuhan "
            f"{', '.join(sorted(caps)) or '-'} (context {context}); tersedia: {', '.join(discovered[:5])}"
        )

    @staticmethod
    def _has_assistant_tool_calls(data: Dict[str, Any]) -> bool:
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            return False
        first = choices[0] if isinstance(choices[0], dict) else {}
        message = first.get("message") if isinstance(first.get("message"), dict) else {}
        return bool(message.get("tool_calls") or message.get("function_call"))

    @staticmethod
    def _extract_content(data: Dict[str, Any]) -> Optional[str]:
        choices = data.get("choices")
        if isinstance(choices, list) and choices:
            first = choices[0] if isinstance(choices[0], dict) else {}
            message = first.get("message") if isinstance(first.get("message"), dict) else {}
            content = message.get("content")
            if isinstance(content, list):
                text = "".join(
                    str(part.get("text") or "")
                    for part in content
                    if isinstance(part, dict)
                )
                content = text
            if content is None:
                content = first.get("text")
            if content is not None:
                return str(content)
        return None

    def _log(self, record: Dict[str, Any]) -> None:
        record = {"timestamp": _now(), **record}
        append_jsonl(self.usage_log, record)

    # -- execution --------------------------------------------------------
    def complete(self, request: RouteRequest) -> RouteResult:
        plan = self.choose_plan(request)
        fallback = self.policy.get("fallback") or {}
        max_providers = int(fallback.get("max_provider_attempts", 3))
        retries = int(fallback.get("retry_per_provider", 0))
        delay = float(fallback.get("retry_delay_seconds", 0))
        timeout = int(request.timeout or fallback.get("timeout_seconds", 120))

        providers = self.config.providers_for(plan.tier)[:max_providers]
        if not providers:
            message = (
                f"Tier {plan.tier} tidak punya provider aktif "
                f"(transport: {self.config.tier(plan.tier).get('transport')})."
            )
            self._log({
                "event": "route_error", "category": plan.category, "tier": plan.tier,
                "error": message,
            })
            raise TierUnavailableError(message, tier=plan.tier)

        messages = request.messages or [{"role": "user", "content": request.task}]
        total_attempts = 0
        errors: List[str] = []
        started = time.monotonic()

        for provider in providers:
            for attempt in range(retries + 1):
                total_attempts += 1
                attempt_started = time.monotonic()
                try:
                    discovered = self._discover_models(
                        provider, timeout, required=(plan.tier == "local")
                    )
                    model = self._select_model(provider, plan, request, discovered)
                    payload: Dict[str, Any] = {
                        "model": model,
                        "messages": messages,
                        "stream": False,
                    }
                    if request.max_tokens is not None:
                        payload["max_tokens"] = int(request.max_tokens)
                    if request.temperature is not None:
                        payload["temperature"] = request.temperature
                    for key, value in (request.extra or {}).items():
                        if key in ("model", "messages", "stream", "max_tokens", "temperature"):
                            continue
                        if value is not None:
                            payload[key] = value
                    data = self._request_json(
                        provider, "POST", "/chat/completions", payload=payload, timeout=timeout
                    )
                    content = self._extract_content(data)
                    if content is None and not self._has_assistant_tool_calls(data):
                        raise ProviderError(f"{provider.name}: respons tidak berisi jawaban")
                    content = content or ""
                    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
                    latency_ms = int((time.monotonic() - started) * 1000)
                    result = RouteResult(
                        tier=plan.tier,
                        category=plan.category,
                        provider=provider.name,
                        model=model,
                        content=content,
                        usage=usage,
                        attempts=total_attempts,
                        latency_ms=latency_ms,
                        plan=plan,
                        raw=data,
                    )
                    self._log({
                        "event": "route_success",
                        "category": plan.category,
                        "tier": plan.tier,
                        "provider": provider.name,
                        "model": model,
                        "attempts": total_attempts,
                        "latency_ms": latency_ms,
                        "usage": usage,
                        "local_only": plan.local_only,
                        "sensitive": plan.sensitive,
                    })
                    return result
                except ProviderError as exc:
                    error_text = self._redact(str(exc), provider)
                    errors.append(error_text)
                    self._log({
                        "event": "route_error",
                        "category": plan.category,
                        "tier": plan.tier,
                        "provider": provider.name,
                        "attempt": attempt + 1,
                        "latency_ms": int((time.monotonic() - attempt_started) * 1000),
                        "error": error_text,
                        "local_only": plan.local_only,
                        "sensitive": plan.sensitive,
                        "retryable": exc.retryable,
                    })
                    if attempt < retries and exc.retryable:
                        if delay > 0:
                            time.sleep(delay)
                        continue
                    break

        message = (
            f"Semua provider di tier {plan.tier} gagal. Request TIDAK dikirim ke tier lain. "
            + " | ".join(errors[:5])
        )
        self._log({
            "event": "route_failed",
            "category": plan.category,
            "tier": plan.tier,
            "attempts": total_attempts,
            "errors": errors[:10],
            "local_only": plan.local_only,
            "sensitive": plan.sensitive,
        })
        raise TierUnavailableError(message, tier=plan.tier, errors=errors)
