"""Request parsing and validation helpers for the platform API."""

from __future__ import annotations

from typing import Any, Dict, Set, Tuple

from core import approval as approval_gate
from core.exceptions import ValidationError

ALLOWED_APPROVALS: Set[str] = {
    approval_gate.ACTIVE_TESTING,
    approval_gate.EXPLOIT_EXECUTION,
    approval_gate.DESTRUCTIVE_TOOL,
    approval_gate.SENSITIVE_BROWSER_ACTION,
}
MAX_TARGET_LENGTH = 2048


def parse_json_object(payload: Any) -> Dict[str, Any]:
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object")
    return payload


def parse_target(value: Any, *, required: bool = False) -> str:
    if value is None:
        if required:
            raise ValidationError("'target' is required")
        return ""
    if not isinstance(value, str):
        raise ValidationError("'target' must be a string")
    target = value.strip()
    if required and not target:
        raise ValidationError("'target' must not be empty")
    if len(target) > MAX_TARGET_LENGTH:
        raise ValidationError(f"'target' exceeds {MAX_TARGET_LENGTH} characters")
    if "\x00" in target or "\n" in target or "\r" in target:
        raise ValidationError("'target' contains forbidden control characters")
    return target


def parse_options(value: Any) -> Dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValidationError("'options' must be a JSON object")
    forbidden = {"command", "shell", "cmd", "argv"}
    present = forbidden.intersection(value)
    if present:
        raise ValidationError(
            f"Options may not contain command execution keys: {', '.join(sorted(present))}"
        )
    return dict(value)


def parse_approvals(value: Any) -> Tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        raise ValidationError("'approvals' must be a list of action names")
    actions = []
    for item in value:
        action = str(item).strip().lower()
        if action not in ALLOWED_APPROVALS:
            raise ValidationError(
                f"Unknown approval action: {action}",
                details={"allowed": sorted(ALLOWED_APPROVALS)},
            )
        actions.append(action)
    return tuple(sorted(set(actions)))


def parse_run_request(payload: Dict[str, Any]) -> Dict[str, Any]:
    options = parse_options(payload.get("options"))
    approvals = parse_approvals(payload.get("approvals"))
    if approvals:
        options["approvals"] = list(approvals)
    for key in ("active", "rate_limit", "run_gdb", "execute_poc"):
        if key in payload and key not in options:
            options[key] = bool(payload[key])
    token = payload.get("approval_token")
    if token is not None and not isinstance(token, str):
        raise ValidationError("'approval_token' must be a string")
    return {
        "target": parse_target(payload.get("target")),
        "options": options,
        "approval_token": token,
    }


def parse_module_path(name: str) -> str:
    cleaned = (name or "").strip().lower().replace("-", "_")
    if not cleaned.replace("_", "").isalnum():
        raise ValidationError("Module name must contain only letters, digits and underscores")
    return cleaned
