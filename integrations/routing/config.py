"""Load and validate the shared routing policy and model registry."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

from integrations.common import ConfigError, config_dir, expand_env, load_yaml


@dataclass
class ProviderConfig:
    name: str
    tier: str
    transport: str
    endpoint: str
    model: str = "auto"
    api_key_env: str = ""
    profile: str = ""
    enabled: bool = True


@dataclass
class ModelConfig:
    id: str
    tier: str
    context: int = 0
    capabilities: List[str] = field(default_factory=list)
    repo: str = ""
    file: str = ""
    default: bool = False
    manual_only: bool = False
    preferred_for: List[str] = field(default_factory=list)


@dataclass
class RoutingConfig:
    policy: Dict[str, Any]
    models: List[ModelConfig]
    cloud_models: List[ModelConfig]
    providers: Dict[str, Dict[str, List[ProviderConfig]]]
    categories: Dict[str, Dict[str, Any]]
    classification: Dict[str, List[str]]
    source_dir: Path

    @property
    def routing(self) -> Dict[str, Any]:
        return self.policy["routing"]

    def tier(self, name: str) -> Dict[str, Any]:
        return self.routing["tiers"][name]

    def providers_for(self, tier: str) -> List[ProviderConfig]:
        transport = self.tier(tier).get("transport", "direct")
        items = self.providers.get(tier, {}).get(transport, [])
        return [item for item in items if item.enabled]


def _as_list(value: Any, field_name: str) -> List[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ConfigError(f"'{field_name}' harus berupa list")
    return [str(item) for item in value]


def _require_bool(value: Any, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"'{field_name}' harus true atau false")
    return value


def validate_policy(policy: Dict[str, Any]) -> Dict[str, Any]:
    routing = policy.get("routing")
    if not isinstance(routing, dict):
        raise ConfigError("Bagian 'routing' wajib ada")

    if routing.get("strategy") != "automatic":
        raise ConfigError("routing.strategy harus 'automatic'")
    if routing.get("priority") != "local":
        raise ConfigError("routing.priority harus 'local'")

    fallback = routing.get("fallback")
    if not isinstance(fallback, dict):
        raise ConfigError("routing.fallback wajib ada")
    if fallback.get("policy") != "same-tier":
        raise ConfigError(
            "routing.fallback.policy harus 'same-tier'; fallback lintas tier dilarang"
        )
    for key in ("max_provider_attempts", "retry_per_provider", "retry_delay_seconds"):
        if not isinstance(fallback.get(key, 0), (int, float)):
            raise ConfigError(f"routing.fallback.{key} harus angka")

    tiers = routing.get("tiers")
    if not isinstance(tiers, dict):
        raise ConfigError("routing.tiers wajib ada")
    for name in ("local", "cloud"):
        tier = tiers.get(name)
        if not isinstance(tier, dict):
            raise ConfigError(f"routing.tiers.{name} wajib ada")
        _require_bool(tier.get("enabled"), f"routing.tiers.{name}.enabled")
        if not tier.get("transport"):
            raise ConfigError(f"routing.tiers.{name}.transport wajib ada")

    privacy = routing.setdefault("privacy", {})
    if privacy.get("mode", "automatic") not in ("automatic", "local-only"):
        raise ConfigError("routing.privacy.mode harus 'automatic' atau 'local-only'")
    _as_list(privacy.get("local_only_categories"), "routing.privacy.local_only_categories")
    if "sensitive_detection" in privacy and not isinstance(privacy["sensitive_detection"], bool):
        raise ConfigError("routing.privacy.sensitive_detection harus true atau false")

    categories = routing.get("categories")
    if not isinstance(categories, dict) or not categories:
        raise ConfigError("routing.categories wajib ada dan tidak kosong")
    for name, spec in categories.items():
        if not isinstance(spec, dict):
            raise ConfigError(f"routing.categories.{name} harus berupa object")
        _as_list(spec.get("capabilities"), f"routing.categories.{name}.capabilities")

    classification = routing.get("classification", {})
    if classification is not None and not isinstance(classification, dict):
        raise ConfigError("routing.classification harus berupa object")
    return policy


def _models_from(raw: Any, tier: str, field_name: str) -> List[ModelConfig]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ConfigError(f"'{field_name}' harus berupa list")
    models: List[ModelConfig] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict) or not item.get("id"):
            raise ConfigError(f"{field_name}[{index}] wajib punya 'id'")
        context = item.get("context", 0)
        if not isinstance(context, int) or context < 0:
            raise ConfigError(f"{field_name}[{index}].context harus angka >= 0")
        models.append(ModelConfig(
            id=str(item["id"]),
            tier=tier,
            context=context,
            capabilities=_as_list(item.get("capabilities"), f"{field_name}[{index}].capabilities"),
            repo=str(item.get("repo") or ""),
            file=str(item.get("file") or ""),
            default=bool(item.get("default")),
            manual_only=bool(item.get("manual_only")),
            preferred_for=_as_list(item.get("preferred_for"), f"{field_name}[{index}].preferred_for"),
        ))
    return models


def _providers_from(raw: Any) -> Dict[str, Dict[str, List[ProviderConfig]]]:
    if not isinstance(raw, dict):
        raise ConfigError("Bagian 'providers' wajib ada")
    result: Dict[str, Dict[str, List[ProviderConfig]]] = {}
    for tier, transports in raw.items():
        if tier not in ("local", "cloud"):
            raise ConfigError(f"providers.{tier} tidak dikenal (hanya local/cloud)")
        if not isinstance(transports, dict):
            raise ConfigError(f"providers.{tier} harus berupa object")
        result[tier] = {}
        for transport, items in transports.items():
            if not isinstance(items, list):
                raise ConfigError(f"providers.{tier}.{transport} harus berupa list")
            parsed: List[ProviderConfig] = []
            for index, item in enumerate(items):
                if not isinstance(item, dict) or not item.get("name"):
                    raise ConfigError(f"providers.{tier}.{transport}[{index}] wajib punya 'name'")
                parsed.append(ProviderConfig(
                    name=str(item["name"]),
                    tier=tier,
                    transport=str(transport),
                    endpoint=str(item.get("endpoint") or "").rstrip("/"),
                    model=str(item.get("model") or "auto"),
                    api_key_env=str(item.get("api_key_env") or ""),
                    profile=str(item.get("profile") or ""),
                    enabled=bool(item.get("enabled", True)),
                ))
            result[tier][transport] = parsed
    return result


def _validate_models(
    models: List[ModelConfig],
    cloud_models: List[ModelConfig],
    categories: Dict[str, Any],
) -> None:
    if not models:
        raise ConfigError("Model registry wajib punya minimal satu model lokal")
    ids = [model.id for model in models] + [model.id for model in cloud_models]
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    if duplicates:
        raise ConfigError(f"ID model duplikat di models.yaml: {', '.join(duplicates)}")
    defaults = [model for model in models if model.default]
    if len(defaults) > 1:
        raise ConfigError(
            "Hanya satu model lokal yang boleh memakai default: true "
            f"(ditemukan: {', '.join(m.id for m in defaults)})"
        )
    for model in models + cloud_models:
        unknown = [name for name in model.preferred_for if name not in categories]
        if unknown:
            raise ConfigError(
                f"preferred_for model '{model.id}' berisi kategori tak dikenal: "
                f"{', '.join(unknown)}"
            )


def _is_loopback_endpoint(endpoint: str) -> bool:
    host = (urlparse(endpoint).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1") or host.startswith("127.")


def _validate_gateway_endpoints(providers: Dict[str, Dict[str, List[ProviderConfig]]]) -> None:
    """Keep OmniRoute bound to localhost unless the user explicitly opts out."""
    allow_remote = os.environ.get("GH0ST_ALLOW_REMOTE_GATEWAY") == "1"
    if allow_remote:
        return
    for tier, transports in providers.items():
        for transport, items in transports.items():
            if transport != "omniroute":
                continue
            for provider in items:
                if not provider.enabled or not provider.endpoint:
                    continue
                if not _is_loopback_endpoint(provider.endpoint):
                    raise ConfigError(
                        f"Endpoint gateway '{provider.name}' ({provider.endpoint}) bukan localhost. "
                        "Bind gateway ke 127.0.0.1, atau set GH0ST_ALLOW_REMOTE_GATEWAY=1 "
                        "bila endpoint remote memang disengaja."
                    )


def load_routing_config(directory: Path | None = None) -> RoutingConfig:
    base = Path(directory) if directory else config_dir()
    policy = load_yaml(base / "routing" / "routing.yaml")
    validate_policy(policy)
    routing = policy["routing"]

    # Transport configured for a tier must exist in providers.
    for tier_name in ("local", "cloud"):
        transport = routing["tiers"][tier_name].get("transport")
        providers = policy.setdefault("providers", {})
        if transport not in (providers.get(tier_name) or {}):
            raise ConfigError(
                f"Transport '{transport}' untuk tier {tier_name} tidak ada di bagian providers"
            )

    models_doc = load_yaml(base / "ai" / "models.yaml")
    models = _models_from(models_doc.get("models"), "local", "models")
    cloud_models = _models_from(models_doc.get("cloud_models"), "cloud", "cloud_models")
    _validate_models(models, cloud_models, routing["categories"])

    local_only = routing.get("privacy", {}).get("local_only_categories") or []
    for category in local_only:
        if category not in routing["categories"]:
            raise ConfigError(f"privacy.local_only_categories berisi kategori tak dikenal: {category}")

    providers = _providers_from(expand_env(policy.get("providers")))
    _validate_gateway_endpoints(providers)

    return RoutingConfig(
        policy=policy,
        models=models,
        cloud_models=cloud_models,
        providers=providers,
        categories=routing["categories"],
        classification=routing.get("classification") or {},
        source_dir=base,
    )
