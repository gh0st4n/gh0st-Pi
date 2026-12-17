"""Central configuration for the HexStrike modular platform.

All runtime configuration comes from environment variables or from this
package. Source modules must not hardcode ports, paths or timeouts.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = Path(os.environ.get("HEXSTRIKE_CONFIG_DIR", PROJECT_ROOT / "config")).resolve()
TOOLS_CONFIG = CONFIG_DIR / "tools.yaml"
AGENTS_CONFIG = CONFIG_DIR / "agents.yaml"

VALID_SCOPE_MODES = ("local", "allowlist", "open")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= minimum else default


def _env_path(name: str, default: Optional[Path]) -> Optional[Path]:
    raw = os.environ.get(name)
    if raw:
        return Path(raw).expanduser().resolve()
    return default


def _env_tuple(name: str) -> Tuple[str, ...]:
    raw = os.environ.get(name, "")
    return tuple(part.strip() for part in raw.split(",") if part.strip())


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for the platform."""

    host: str = "127.0.0.1"
    port: int = 8888
    api_token: Optional[str] = None

    # Scope enforcement: local = loopback/private only, allowlist = explicit
    # hosts only, open = no target restriction (not recommended).
    scope_mode: str = "local"
    allowed_targets: Tuple[str, ...] = ()
    scope_file: Optional[Path] = None

    data_dir: Path = PROJECT_ROOT / "data"
    config_dir: Path = CONFIG_DIR
    browser_config_path: Optional[Path] = None

    cache_enabled: bool = True
    cache_ttl: int = 900
    cache_max_entries: int = 512

    tool_timeout: int = 300
    max_output_bytes: int = 1_000_000
    max_workers: int = 4

    # Active testing and destructive tool runs need an approval token.
    require_approval: bool = True
    approval_token: Optional[str] = None

    log_level: str = "INFO"
    log_file: Optional[Path] = None
    log_json: bool = True

    # Shared gh0st-Pi Task Router endpoint. The router owns tier selection
    # and fallback; HexStrike only sends requests to it.
    router_endpoint: str = "http://127.0.0.1:8090/v1"
    router_timeout: int = 180

    redact_env_vars: Tuple[str, ...] = (
        "HEXSTRIKE_API_TOKEN",
        "HEXSTRIKE_APPROVAL_TOKEN",
        "HEXSTRIKE_TOOL_TOKEN",
        "AWS_SECRET_ACCESS_KEY",
        "GITHUB_TOKEN",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "OMNIROUTE_API_KEY",
        "GH0ST_CLOUD_API_KEY",
        "LLAMA_API_KEY",
    )

    @property
    def artifacts_dir(self) -> Path:
        return self.data_dir / "artifacts"

    @property
    def tools_config(self) -> Path:
        return self.config_dir / "tools.yaml"

    @property
    def agents_config(self) -> Path:
        return self.config_dir / "agents.yaml"

    @property
    def browser_config(self) -> Path:
        return self.browser_config_path or (self.config_dir / "browser.yaml")

    @property
    def secret_values(self) -> Tuple[str, ...]:
        """Values that must never appear in logs or reports."""
        values = []
        if self.api_token:
            values.append(self.api_token)
        if self.approval_token:
            values.append(self.approval_token)
        for name in self.redact_env_vars:
            value = os.environ.get(name)
            if value:
                values.append(value)
        return tuple(sorted(set(values), key=len, reverse=True))

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls) -> "Settings":
        scope_mode = os.environ.get("HEXSTRIKE_SCOPE_MODE", "local").strip().lower()
        if scope_mode not in VALID_SCOPE_MODES:
            scope_mode = "local"
        return cls(
            host=os.environ.get("HEXSTRIKE_HOST", "127.0.0.1"),
            port=_env_int("HEXSTRIKE_PORT", 8888),
            api_token=os.environ.get("HEXSTRIKE_API_TOKEN") or None,
            scope_mode=scope_mode,
            allowed_targets=_env_tuple("HEXSTRIKE_ALLOWED_TARGETS"),
            scope_file=_env_path("HEXSTRIKE_SCOPE_FILE", None),
            data_dir=_env_path("HEXSTRIKE_DATA_DIR", PROJECT_ROOT / "data") or PROJECT_ROOT / "data",
            browser_config_path=_env_path("HEXSTRIKE_BROWSER_CONFIG", None),
            cache_enabled=_env_bool("HEXSTRIKE_CACHE_ENABLED", True),
            cache_ttl=_env_int("HEXSTRIKE_CACHE_TTL", 900),
            cache_max_entries=_env_int("HEXSTRIKE_CACHE_MAX_ENTRIES", 512),
            tool_timeout=_env_int("HEXSTRIKE_TOOL_TIMEOUT", 300),
            max_output_bytes=_env_int("HEXSTRIKE_MAX_OUTPUT_BYTES", 1_000_000, minimum=1024),
            max_workers=_env_int("HEXSTRIKE_MAX_WORKERS", 4),
            require_approval=_env_bool("HEXSTRIKE_REQUIRE_APPROVAL", True),
            approval_token=os.environ.get("HEXSTRIKE_APPROVAL_TOKEN") or None,
            log_level=os.environ.get("HEXSTRIKE_LOG_LEVEL", "INFO").upper(),
            log_file=_env_path("HEXSTRIKE_LOG_FILE", None),
            log_json=_env_bool("HEXSTRIKE_LOG_JSON", True),
            router_endpoint=(
                os.environ.get("GH0ST_ROUTER_ENDPOINT")
                or f"http://127.0.0.1:{os.environ.get('GH0ST_ROUTER_PORT', '8090')}/v1"
            ),
            router_timeout=_env_int("GH0ST_ROUTER_TIMEOUT", 180),
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()


def reset_settings_cache() -> None:
    """Drop the cached settings, used by tests that patch the environment."""
    get_settings.cache_clear()
