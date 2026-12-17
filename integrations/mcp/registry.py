"""MCP registry: load servers.yaml, expand paths, persist user overrides."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from integrations.common import (
    ConfigError,
    config_dir,
    expand_placeholders,
    load_yaml,
    read_json,
    resolve_paths,
    write_json,
)


class MCPRegistryError(ConfigError):
    """Invalid registry entry or unknown server."""


@dataclass
class MCPServer:
    name: str
    enabled: bool
    kind: str
    lazy: bool
    description: str
    note: str = ""
    pi: Dict[str, Any] = field(default_factory=dict)
    service: Dict[str, Any] = field(default_factory=dict)

    @property
    def pi_enabled(self) -> bool:
        return bool(self.pi.get("enabled", True)) and bool(self.pi)

    @property
    def pi_command(self) -> str:
        return str(self.pi.get("command") or "")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "enabled": self.enabled,
            "kind": self.kind,
            "lazy": self.lazy,
            "description": self.description,
            "note": self.note,
            "pi_command": self.pi_command,
        }


class MCPRegistry:
    """Registry plus user override state. Does not start any server."""

    def __init__(
        self,
        servers: Dict[str, MCPServer],
        *,
        state_path: Path,
        source_path: Optional[Path] = None,
    ) -> None:
        self.servers = servers
        self.state_path = state_path
        self.source_path = source_path

    # -- persistence ------------------------------------------------------
    def _read_state(self) -> Dict[str, Any]:
        data = read_json(self.state_path, default={})
        if not isinstance(data, dict):
            data = {}
        overrides = data.get("overrides")
        managed = data.get("managed")
        return {
            "overrides": overrides if isinstance(overrides, dict) else {},
            "managed": [str(item) for item in managed] if isinstance(managed, list) else [],
        }

    def _write_state(self, state: Dict[str, Any]) -> None:
        clean = {
            "overrides": {
                str(k): bool(v) for k, v in (state.get("overrides") or {}).items()
                if str(k) in self.servers
            },
            "managed": sorted({str(item) for item in (state.get("managed") or [])}),
        }
        write_json(self.state_path, clean, mode=0o600)

    # -- queries ----------------------------------------------------------
    def get(self, name: str) -> MCPServer:
        server = self.servers.get(name)
        if server is None:
            raise MCPRegistryError(
                f"MCP server tidak dikenal: '{name}'. Lihat: gh0st-ai mcp list"
            )
        return server

    def names(self) -> List[str]:
        return sorted(self.servers)

    def enabled_servers(self) -> List[MCPServer]:
        return [self.servers[name] for name in sorted(self.servers) if self.servers[name].enabled]

    def pi_servers(self) -> List[MCPServer]:
        return [s for s in self.enabled_servers() if s.pi_enabled]

    def managed(self) -> List[str]:
        return self._read_state()["managed"]

    def set_enabled(self, name: str, enabled: bool) -> MCPServer:
        server = self.get(name)
        server.enabled = bool(enabled)
        state = self._read_state()
        state["overrides"][name] = bool(enabled)
        self._write_state(state)
        return server

    def set_managed(self, names: List[str]) -> None:
        state = self._read_state()
        state["managed"] = list(names)
        self._write_state(state)


SERVER_KEYS = ("enabled", "lazy", "kind", "description", "note", "pi", "service")
PI_KEYS = (
    "command", "args", "env", "url", "exposure", "description",
    "bearer_token_env_var", "enabled", "cwd",
)
SERVICE_KEYS = ("command", "health_url", "pid_file", "log_file", "start_timeout")
EXPOSURE_VALUES = ("codemode", "deferred", "direct", "hidden")


def _reject_unknown(where: str, data: Dict[str, Any], allowed: tuple) -> None:
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        raise MCPRegistryError(
            f"{where} punya key tidak dikenal: {', '.join(unknown)} "
            f"(boleh: {', '.join(allowed)})"
        )


def _is_http_url(value: Any) -> bool:
    text = str(value or "").strip()
    return text.startswith(("http://", "https://")) and " " not in text


def _parse_server(name: str, raw: Dict[str, Any], paths: Dict[str, str]) -> MCPServer:
    if not isinstance(raw, dict):
        raise MCPRegistryError(f"servers.{name} harus berupa object")
    _reject_unknown(f"servers.{name}", raw, SERVER_KEYS)
    kind = str(raw.get("kind") or "stdio")
    if kind not in ("stdio", "http_service", "note"):
        raise MCPRegistryError(f"servers.{name}.kind tidak dikenal: {kind}")
    pi = raw.get("pi") or {}
    service = raw.get("service") or {}
    if not isinstance(pi, dict):
        raise MCPRegistryError(f"servers.{name}.pi harus berupa object")
    if not isinstance(service, dict):
        raise MCPRegistryError(f"servers.{name}.service harus berupa object")
    _reject_unknown(f"servers.{name}.pi", pi, PI_KEYS)
    _reject_unknown(f"servers.{name}.service", service, SERVICE_KEYS)

    pi = expand_placeholders(pi, paths)
    service = expand_placeholders(service, paths)
    if pi:
        if not pi.get("command") and not pi.get("url"):
            raise MCPRegistryError(f"servers.{name}.pi wajib punya 'command' atau 'url'")
        if pi.get("url") and not _is_http_url(pi["url"]):
            raise MCPRegistryError(f"servers.{name}.pi.url harus http:// atau https://")
        exposure = pi.get("exposure")
        if exposure is not None and str(exposure) not in EXPOSURE_VALUES:
            raise MCPRegistryError(
                f"servers.{name}.pi.exposure harus salah satu: {', '.join(EXPOSURE_VALUES)}"
            )
        args = pi.get("args") or []
        if not isinstance(args, list):
            raise MCPRegistryError(f"servers.{name}.pi.args harus berupa list")
        pi["args"] = [str(item) for item in args]
        env = pi.get("env") or {}
        if not isinstance(env, dict):
            raise MCPRegistryError(f"servers.{name}.pi.env harus berupa object")
        pi["env"] = {str(k): str(v) for k, v in env.items()}
    if service:
        command = service.get("command") or []
        if isinstance(command, str):
            command = [command]
        if not isinstance(command, list):
            raise MCPRegistryError(f"servers.{name}.service.command harus berupa list")
        service["command"] = [str(item) for item in command]
        if service.get("health_url") and not _is_http_url(service["health_url"]):
            raise MCPRegistryError(f"servers.{name}.service.health_url harus http:// atau https://")
        if "start_timeout" in service and not isinstance(service["start_timeout"], int):
            raise MCPRegistryError(
                f"servers.{name}.service.start_timeout harus berupa integer"
            )

    return MCPServer(
        name=name,
        enabled=bool(raw.get("enabled", False)),
        kind=kind,
        lazy=bool(raw.get("lazy", True)),
        description=str(raw.get("description") or ""),
        note=str(raw.get("note") or ""),
        pi=pi,
        service=service,
    )


def load_registry(
    *,
    directory: Optional[Path] = None,
    state_path: Optional[Path] = None,
    paths: Optional[Dict[str, str]] = None,
) -> MCPRegistry:
    base = Path(directory) if directory else config_dir()
    resolved_paths = paths or resolve_paths()
    doc = load_yaml(base / "mcp" / "servers.yaml")
    raw_servers = doc.get("servers")
    if not isinstance(raw_servers, dict) or not raw_servers:
        raise MCPRegistryError("config/mcp/servers.yaml tidak punya daftar servers")

    servers: Dict[str, MCPServer] = {}
    for name, raw in raw_servers.items():
        if not isinstance(name, str) or not name.strip():
            raise MCPRegistryError("Nama server MCP tidak valid")
        servers[name] = _parse_server(name, raw, resolved_paths)

    if state_path is None:
        env_state = os.environ.get("GH0ST_MCP_STATE_FILE")
        if env_state:
            state_path = Path(env_state)
        else:
            state_path = Path(resolved_paths["HOME"]) / ".config" / "gh0st-pi" / "mcp-state.json"
    registry = MCPRegistry(servers, state_path=Path(state_path), source_path=base / "mcp" / "servers.yaml")

    # Apply user overrides (enable/disable) without editing the read-only app config.
    state = registry._read_state()
    for name, value in state["overrides"].items():
        if name not in servers:
            continue
        servers[name].enabled = bool(value)
    return registry
