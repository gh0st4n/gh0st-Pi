"""Shared helpers for gh0st-Pi runtime modules.

Paths are resolved from the environment, the installer state file and safe
defaults. Everything here is read-only with respect to the system.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")

DEFAULT_PATHS: Dict[str, str] = {
    "GH0ST_ROOT": "/opt/gh0st-pi",
    "LLAMA_HOME": "/opt/gh0st-pi/llama",
    "LLAMA_MODELS": "/opt/gh0st-pi/models",
    "LLAMA_USER": "_llama",
    "HEX_DIR": "/opt/gh0st-pi/tools/hexstrike-ai",
    "HEX_PORT": "8888",
    "ROUTER_PORT": "8090",
    "BIN_DIR": "/usr/local/bin",
    "SV": "/etc/sv/llama",
    "SVLOG_DIR": "/var/log/llama",
    "PORT": "8080",
    "DEFAULT_MODEL_FILE": "Qwen3-4B-Q4_K_M.gguf",
    "WORKSPACE": "/opt/gh0st-pi/workspace",
    "MODEL_FILES": "Qwen3-4B-Q4_K_M.gguf",
}


class ConfigError(RuntimeError):
    """Configuration is missing or invalid."""


def app_dir() -> Path:
    """Directory that contains config/, integrations/, skills/."""
    env = os.environ.get("GH0ST_APP_DIR")
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parent.parent


def config_dir() -> Path:
    env = os.environ.get("GH0ST_CONFIG_DIR")
    if env:
        return Path(env).resolve()
    return app_dir() / "config"


def read_state_file(path: Path) -> Dict[str, str]:
    """Read KEY='value' lines from the installer state file without executing it."""
    values: Dict[str, str] = {}
    if not path.is_file():
        return values
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return values
    for line in text.splitlines():
        line = line.strip()
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)='(.*)'$", line)
        if match:
            values[match.group(1)] = match.group(2)
    return values


def resolve_paths() -> Dict[str, str]:
    """Return resolved paths and service settings as strings."""
    root = os.environ.get("GH0ST_ROOT") or DEFAULT_PATHS["GH0ST_ROOT"]
    state_path = Path(os.environ.get("GH0ST_STATE_FILE") or Path(root) / ".gh0st-pi-state")
    state = read_state_file(state_path)

    resolved = dict(DEFAULT_PATHS)
    resolved.update({k: v for k, v in state.items() if v})
    if os.environ.get("GH0ST_ROOT"):
        resolved["GH0ST_ROOT"] = os.environ["GH0ST_ROOT"]
    for key in ("GH0ST_ROOT", "LLAMA_HOME", "LLAMA_MODELS", "LLAMA_USER", "HEX_DIR",
                "HEX_PORT", "ROUTER_PORT", "BIN_DIR", "SV", "SVLOG_DIR", "PORT", "WORKSPACE",
                "DEFAULT_MODEL_FILE", "MODEL_FILES"):
        env_value = os.environ.get(key)
        if env_value:
            resolved[key] = env_value

    # Keep derived values consistent when a root override is used.
    root = resolved["GH0ST_ROOT"]
    if not os.environ.get("LLAMA_HOME") and not state.get("LLAMA_HOME"):
        resolved["LLAMA_HOME"] = f"{root}/llama"
    if not os.environ.get("LLAMA_MODELS") and not state.get("LLAMA_MODELS"):
        resolved["LLAMA_MODELS"] = f"{root}/models"
    if not os.environ.get("HEX_DIR") and not state.get("HEX_DIR"):
        resolved["HEX_DIR"] = f"{root}/tools/hexstrike-ai"
    if not os.environ.get("WORKSPACE") and not state.get("WORKSPACE"):
        resolved["WORKSPACE"] = f"{root}/workspace"

    if os.environ.get("GH0ST_ROUTER_PORT"):
        resolved["ROUTER_PORT"] = os.environ["GH0ST_ROUTER_PORT"]
    resolved["ROUTER_ENDPOINT"] = (
        os.environ.get("GH0ST_ROUTER_ENDPOINT")
        or f"http://127.0.0.1:{resolved['ROUTER_PORT']}/v1"
    )
    resolved["HEX_ENV"] = os.environ.get("HEX_ENV") or f"{resolved['HEX_DIR']}/hexstrike-env"
    resolved["GH0ST_STATE"] = os.environ.get("GH0ST_STATE") or f"{root}/state"
    resolved["HOME"] = os.environ.get("HOME", str(Path.home()))
    resolved["STATE_FILE"] = str(state_path)
    return resolved


def expand_env(value: Any) -> Any:
    """Expand ${VAR} and ${VAR:-default} in strings, recursively."""
    if isinstance(value, str):
        def _replace(match: re.Match[str]) -> str:
            name, default = match.group(1), match.group(2)
            return os.environ.get(name, default if default is not None else "")

        return ENV_PATTERN.sub(_replace, value)
    if isinstance(value, dict):
        return {key: expand_env(item) for key, item in value.items()}
    if isinstance(value, list):
        return [expand_env(item) for item in value]
    return value


def expand_placeholders(value: Any, paths: Dict[str, str]) -> Any:
    """Replace {GH0ST_ROOT}-style placeholders using resolved paths."""
    if isinstance(value, str):
        result = value
        for key, replacement in paths.items():
            result = result.replace("{" + key + "}", str(replacement))
        return result
    if isinstance(value, dict):
        return {key: expand_placeholders(item, paths) for key, item in value.items()}
    if isinstance(value, list):
        return [expand_placeholders(item, paths) for item in value]
    return value


def load_yaml(path: Path) -> Any:
    """Load a YAML file. PyYAML is a small system dependency (python3-yaml)."""
    try:
        import yaml  # type: ignore
    except ImportError as exc:  # pragma: no cover - depends on host packages
        raise ConfigError(
            "PyYAML tidak tersedia. Pasang dengan: sudo xbps-install -S python3-yaml"
        ) from exc
    if not path.is_file():
        raise ConfigError(f"File konfigurasi tidak ditemukan: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ConfigError(f"YAML tidak valid di {path}: {exc}") from exc
    if data is None:
        return {}
    return data


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, data: Any, mode: Optional[int] = None) -> None:
    ensure_parent(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if mode is not None:
        os.chmod(tmp, mode)
    os.replace(tmp, path)


def append_jsonl(path: Path, record: Dict[str, Any]) -> None:
    try:
        ensure_parent(path)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, default=str) + "\n")
    except OSError:
        # Usage logging must never break a request.
        pass
