"""Configuration package: settings plus YAML metadata for tools and agents."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Dict

from core.exceptions import ConfigurationError

from .settings import (
    AGENTS_CONFIG,
    CONFIG_DIR,
    PROJECT_ROOT,
    TOOLS_CONFIG,
    Settings,
    get_settings,
    reset_settings_cache,
)


def load_yaml(path: Path, *, required: bool = False) -> Dict[str, Any]:
    """Load a YAML document. Returns an empty dict when it does not exist."""
    if not path.exists():
        if required:
            raise ConfigurationError(f"Configuration file not found: {path}")
        return {}
    try:
        import yaml  # imported lazily so missing PyYAML has a clear error
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise ConfigurationError(
            "PyYAML is required to read configuration files. Install it with "
            "'pip install pyyaml'."
        ) from exc
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        raise ConfigurationError(f"Invalid YAML in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigurationError(f"Top level of {path} must be a mapping")
    return data


@lru_cache(maxsize=8)
def load_tools_config() -> Dict[str, Any]:
    return load_yaml(get_settings().tools_config)


@lru_cache(maxsize=8)
def load_agents_config() -> Dict[str, Any]:
    return load_yaml(get_settings().agents_config)


@lru_cache(maxsize=4)
def _load_browser_config(path_text: str) -> "BrowserConfig":
    from config.browser import BrowserConfig

    return BrowserConfig.load(Path(path_text) if path_text else None)


def get_browser_config(settings: Any = None) -> "BrowserConfig":
    """Validated browser configuration for the current settings."""
    resolved = settings or get_settings()
    path = getattr(resolved, "browser_config", None)
    return _load_browser_config(str(path) if path else "")


def clear_config_cache() -> None:
    load_tools_config.cache_clear()
    load_agents_config.cache_clear()
    _load_browser_config.cache_clear()


__all__ = [
    "AGENTS_CONFIG",
    "CONFIG_DIR",
    "PROJECT_ROOT",
    "TOOLS_CONFIG",
    "Settings",
    "clear_config_cache",
    "get_browser_config",
    "get_settings",
    "load_agents_config",
    "load_tools_config",
    "load_yaml",
    "reset_settings_cache",
]
