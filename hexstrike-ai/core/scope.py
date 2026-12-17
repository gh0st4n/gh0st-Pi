"""Target scope validation for authorized security testing only."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

from core.exceptions import ConfigurationError, ScopeViolation

_HOST_RE = re.compile(r"^[A-Za-z0-9._-]{1,253}$")
_LOCAL_HOSTNAMES = {"localhost", "localhost.localdomain"}


def extract_host(target: str) -> str:
    """Return the host part of a URL, host:port, CIDR or bare hostname."""
    value = (target or "").strip()
    if not value:
        raise ScopeViolation("Target must not be empty")
    if "://" in value:
        parsed = urlparse(value)
        host = parsed.hostname or ""
    elif value.startswith("["):
        end = value.find("]")
        host = value[1:end] if end > 0 else value
    else:
        host = value.split("/", 1)[0]
        if host.count(":") == 1:
            host = host.split(":", 1)[0]
    host = host.strip().strip("[]").rstrip(".")
    if not host:
        raise ScopeViolation(f"Cannot extract a host from target: {target!r}")
    return host.lower()


def _is_private(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host in _LOCAL_HOSTNAMES or host.endswith(".localhost") or host.endswith(".local")
    return (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
    )


@dataclass(frozen=True)
class ScopeEntry:
    """One allow or deny rule. Supports exact hosts, CIDR and '*.domain'."""

    pattern: str
    allow: bool = True

    def matches(self, host: str) -> bool:
        pattern = self.pattern.strip().lower()
        if not pattern:
            return False
        if pattern == "*":
            return True
        if pattern.startswith("*."):
            suffix = pattern[1:]  # ".example.com"
            return host.endswith(suffix) or host == pattern[2:]
        if "/" in pattern:
            try:
                network = ipaddress.ip_network(pattern, strict=False)
            except ValueError:
                return False
            try:
                return ipaddress.ip_address(host) in network
            except ValueError:
                return False
        try:
            return ipaddress.ip_address(host) == ipaddress.ip_address(pattern)
        except ValueError:
            return host == pattern or host.endswith("." + pattern)


class Scope:
    """Ordered allow/deny scope with a fallback policy."""

    def __init__(self, entries: Iterable[ScopeEntry] = (), default_allow: bool = False) -> None:
        self.entries: Tuple[ScopeEntry, ...] = tuple(entries)
        self.default_allow = default_allow

    @classmethod
    def from_dict(cls, data: dict, *, default_allow: bool = False) -> "Scope":
        entries: List[ScopeEntry] = []
        for item in data.get("out_of_scope", []) or []:
            entries.append(ScopeEntry(str(item), allow=False))
        for item in data.get("in_scope", []) or []:
            entries.append(ScopeEntry(str(item), allow=True))
        return cls(entries, default_allow=default_allow)

    @classmethod
    def from_file(cls, path: Path, *, default_allow: bool = False) -> "Scope":
        if not path.exists():
            raise ConfigurationError(f"Scope file not found: {path}")
        raw = path.read_text(encoding="utf-8")
        if path.suffix.lower() in (".json",):
            import json

            data = json.loads(raw)
        else:
            from config import load_yaml

            data = load_yaml(path, required=True)
        return cls.from_dict(data or {}, default_allow=default_allow)

    @classmethod
    def local_only(cls) -> "Scope":
        return cls((), default_allow=True)

    def combine(self, other: "Scope") -> "Scope":
        return Scope(self.entries + other.entries, default_allow=self.default_allow or other.default_allow)

    def check(self, target: str) -> Tuple[bool, str]:
        try:
            host = extract_host(target)
        except ScopeViolation as exc:
            return False, exc.message
        for entry in self.entries:
            if entry.matches(host):
                if entry.allow:
                    return True, f"Host {host} matches allow rule {entry.pattern}"
                return False, f"Host {host} matches deny rule {entry.pattern}"
        if self.default_allow:
            return True, f"Host {host} allowed by fallback policy"
        return False, f"Host {host} is not in the authorized scope"

    def validate(self, target: str) -> str:
        allowed, reason = self.check(target)
        if not allowed:
            raise ScopeViolation(reason, details={"target": target})
        return target


class ScopeEnforcer:
    """Builds a Scope from settings and validates targets against it."""

    def __init__(self, mode: str = "local", allowed: Sequence[str] = (), scope: Optional[Scope] = None) -> None:
        self.mode = mode if mode in ("local", "allowlist", "open") else "local"
        self.allowed = tuple(allowed)
        self.scope = scope

    @classmethod
    def from_settings(cls, settings) -> "ScopeEnforcer":
        scope: Optional[Scope] = None
        if settings.scope_file and Path(settings.scope_file).exists():
            scope = Scope.from_file(Path(settings.scope_file))
        return cls(settings.scope_mode, settings.allowed_targets, scope)

    def check(self, target: str) -> Tuple[bool, str]:
        """Non raising policy check used by modules."""
        try:
            host = extract_host(target)
        except ScopeViolation as exc:
            return False, exc.message
        if self.scope is not None and self.scope.entries:
            allowed, reason = self.scope.check(target)
            if allowed:
                return True, reason
            return False, reason
        if self.mode == "open":
            return True, f"Scope mode 'open' allows {host}"
        if any(ScopeEntry(pattern).matches(host) for pattern in self.allowed):
            return True, f"Host {host} matches an allowlist entry"
        if self.mode == "local" and _is_private(host):
            return True, f"Host {host} is local or private"
        return False, (
            f"Host {host} is outside the authorized scope for mode '{self.mode}'"
        )

    def validate(self, target: str) -> str:
        if self.scope is not None and self.scope.entries:
            # A scope document is authoritative: allow matches pass, all else fails.
            allowed, reason = self.scope.check(target)
            if not allowed:
                raise ScopeViolation(reason, details={"target": target})
            return target
        host = extract_host(target)
        if self.mode == "open":
            return target
        if any(ScopeEntry(pattern).matches(host) for pattern in self.allowed):
            return target
        if self.mode == "local" and _is_private(host):
            return target
        raise ScopeViolation(
            f"Host {host} is outside the authorized scope for mode '{self.mode}'. "
            "Add it to HEXSTRIKE_ALLOWED_TARGETS or set HEXSTRIKE_SCOPE_MODE=open "
            "only for systems you own.",
            details={"target": target, "mode": self.mode},
        )

    def validate_optional(self, target: Optional[str]) -> Optional[str]:
        return self.validate(target) if target else None


def merge_settings_scope(settings, scope_doc: dict) -> ScopeEnforcer:
    """Combined settings policy plus a bug bounty scope document."""
    enforcer = ScopeEnforcer.from_settings(settings)
    extra = Scope.from_dict(scope_doc or {})
    if extra.entries:
        enforcer.scope = extra.combine(enforcer.scope) if enforcer.scope else extra
        enforcer.mode = "allowlist"
    return enforcer
