"""Configure Pi Coding Agent to use the shared gh0st-Pi Task Router.

Pi reads custom OpenAI-compatible endpoints from `<agent-dir>/models.json` and
startup defaults from `<agent-dir>/settings.json`. This module writes only the
`gh0st-router` provider and the managed default keys, and removes only those
items on uninstall.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from integrations.common import ConfigError, resolve_paths, write_json
from integrations.routing.config import RoutingConfig

ROUTER_PROVIDER_ID = "gh0st-router"
ROUTER_PROVIDER_NAME = "gh0st-Pi Router"
DEFAULT_MODEL_ID = "gh0st-auto"
LOCAL_MODEL_ID = "gh0st-local"
CLOUD_MODEL_ID = "gh0st-cloud"


def _agent_dir(agent_dir: Optional[Path] = None, paths: Optional[Dict[str, str]] = None) -> Path:
    if agent_dir is not None:
        return Path(agent_dir)
    env_dir = os.environ.get("PI_CODING_AGENT_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    resolved = paths or resolve_paths()
    home = os.environ.get("HOME") or resolved.get("HOME") or str(Path.home())
    return Path(home) / ".pi" / "agent"


def _read_object(path: Path, label: str) -> Dict[str, Any]:
    if not path.exists():
        return {}
    import json

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"{label} tidak bisa dibaca sebagai JSON valid ({path}): {exc}") from None
    if not isinstance(data, dict):
        raise ConfigError(f"{label} harus berupa object JSON ({path})")
    return data


def _model_entry(model_id: str, name: str, context: int) -> Dict[str, Any]:
    context = max(1024, int(context))
    return {
        "id": model_id,
        "name": name,
        "reasoning": False,
        "input": ["text"],
        "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
        "contextWindow": context,
        "maxTokens": min(8192, context),
    }


def build_router_models(config: RoutingConfig,
                        cloud_enabled: Optional[bool] = None) -> List[Dict[str, Any]]:
    local_ctx = max([m.context for m in config.models if m.context > 0] or [16384])
    cloud_ctx = max([m.context for m in config.cloud_models if m.context > 0] or [128000])
    cloud_on = bool(config.tier("cloud").get("enabled"))
    if cloud_enabled is not None:
        cloud_on = bool(cloud_enabled)
    auto_ctx = max(local_ctx, cloud_ctx) if cloud_on else local_ctx
    models = [
        _model_entry(DEFAULT_MODEL_ID, "gh0st Auto (local-first)", auto_ctx),
        _model_entry(LOCAL_MODEL_ID, "gh0st Local Only", local_ctx),
    ]
    if cloud_on:
        models.append(_model_entry(CLOUD_MODEL_ID, "gh0st Cloud (explicit)", cloud_ctx))
    return models


def build_router_provider(base_url: str, config: RoutingConfig,
                          cloud_enabled: Optional[bool] = None) -> Dict[str, Any]:
    return {
        "name": ROUTER_PROVIDER_NAME,
        "baseUrl": base_url.rstrip("/"),
        "api": "openai-completions",
        # The router binds localhost and does not require a real key. Pi needs
        # a non-empty value to consider the provider available.
        "apiKey": "gh0st-local",
        "models": build_router_models(config, cloud_enabled=cloud_enabled),
    }


def sync_pi_router(
    base_url: str,
    config: RoutingConfig,
    *,
    agent_dir: Optional[Path] = None,
    paths: Optional[Dict[str, str]] = None,
    set_default: bool = True,
) -> Dict[str, Any]:
    directory = _agent_dir(agent_dir, paths)
    directory.mkdir(parents=True, exist_ok=True)
    models_path = directory / "models.json"
    settings_path = directory / "settings.json"

    models_doc = _read_object(models_path, "models.json")
    providers = models_doc.get("providers")
    if providers is None:
        providers = {}
    if not isinstance(providers, dict):
        raise ConfigError(f"models.json: 'providers' harus object ({models_path})")
    provider = build_router_provider(base_url, config)
    providers[ROUTER_PROVIDER_ID] = provider
    models_doc["providers"] = providers
    write_json(models_path, models_doc, mode=0o600)

    settings_doc = _read_object(settings_path, "settings.json")
    previous_default = {
        "provider": settings_doc.get("defaultProvider"),
        "model": settings_doc.get("defaultModel"),
    }
    if set_default:
        settings_doc["defaultProvider"] = ROUTER_PROVIDER_ID
        settings_doc["defaultModel"] = DEFAULT_MODEL_ID
        write_json(settings_path, settings_doc, mode=0o600)

    return {
        "provider": ROUTER_PROVIDER_ID,
        "base_url": provider["baseUrl"],
        "models": [m["id"] for m in provider["models"]],
        "models_file": str(models_path),
        "settings_file": str(settings_path),
        "default_set": bool(set_default),
        "default": f"{ROUTER_PROVIDER_ID}/{DEFAULT_MODEL_ID}" if set_default else None,
        "previous_default": previous_default,
    }


def remove_pi_router(
    *,
    agent_dir: Optional[Path] = None,
    paths: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    directory = _agent_dir(agent_dir, paths)
    result: Dict[str, Any] = {"provider_removed": False, "default_cleared": False,
                              "models_file": str(directory / "models.json"),
                              "settings_file": str(directory / "settings.json")}
    models_path = directory / "models.json"
    if models_path.exists():
        models_doc = _read_object(models_path, "models.json")
        providers = models_doc.get("providers")
        if isinstance(providers, dict) and ROUTER_PROVIDER_ID in providers:
            providers.pop(ROUTER_PROVIDER_ID, None)
            write_json(models_path, models_doc, mode=0o600)
            result["provider_removed"] = True

    settings_path = directory / "settings.json"
    if settings_path.exists():
        settings_doc = _read_object(settings_path, "settings.json")
        changed = False
        if settings_doc.get("defaultProvider") == ROUTER_PROVIDER_ID:
            settings_doc.pop("defaultProvider", None)
            settings_doc.pop("defaultModel", None)
            changed = True
            result["default_cleared"] = True
        models = settings_doc.get("enabledModels")
        if isinstance(models, list):
            filtered = [m for m in models if not str(m).startswith(ROUTER_PROVIDER_ID)]
            if filtered != models:
                settings_doc["enabledModels"] = filtered
                changed = True
        levels = settings_doc.get("modelThinkingLevels")
        if isinstance(levels, dict):
            for key in [k for k in levels if str(k).startswith(ROUTER_PROVIDER_ID + "/")]:
                levels.pop(key, None)
                changed = True
        if changed:
            write_json(settings_path, settings_doc, mode=0o600)
    return result
