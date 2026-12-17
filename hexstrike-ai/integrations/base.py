"""Tool adapter contract, parameter validation and config application."""

from __future__ import annotations

import importlib.util
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from core.exceptions import ConfigurationError, ToolUnavailable, ValidationError
from services.process_manager import ProcessResult

RISK_LEVELS = ("low", "medium", "high", "critical")


@dataclass(frozen=True)
class ParameterSpec:
    """Declarative validation rule for one tool parameter."""

    name: str
    type: str = "string"
    required: bool = False
    default: Any = ""
    choices: Tuple[str, ...] = ()
    pattern: Optional[str] = None
    min_length: int = 0
    max_length: int = 500
    minimum: Optional[int] = None
    maximum: Optional[int] = None
    description: str = ""

    def validate(self, value: Any) -> Any:
        if value is None or value == "":
            if self.required:
                raise ValidationError(f"Parameter '{self.name}' is required")
            return self.default

        if self.type in ("int", "integer"):
            try:
                number = int(value)
            except (TypeError, ValueError) as exc:
                raise ValidationError(f"Parameter '{self.name}' must be an integer") from exc
            if self.minimum is not None and number < self.minimum:
                raise ValidationError(f"Parameter '{self.name}' must be >= {self.minimum}")
            if self.maximum is not None and number > self.maximum:
                raise ValidationError(f"Parameter '{self.name}' must be <= {self.maximum}")
            return number

        if self.type == "bool":
            if isinstance(value, bool):
                return value
            return str(value).strip().lower() in ("1", "true", "yes", "on")

        text = str(value).strip()
        if "\x00" in text or "\n" in text or "\r" in text:
            raise ValidationError(f"Parameter '{self.name}' contains forbidden control characters")
        if len(text) < self.min_length:
            raise ValidationError(f"Parameter '{self.name}' is too short")
        if len(text) > self.max_length:
            raise ValidationError(f"Parameter '{self.name}' exceeds {self.max_length} characters")
        if self.choices and text not in self.choices:
            raise ValidationError(
                f"Parameter '{self.name}' must be one of: {', '.join(self.choices)}"
            )
        if self.pattern and not re.fullmatch(self.pattern, text):
            raise ValidationError(f"Parameter '{self.name}' has an invalid format")
        if self.type in ("path", "dir"):
            candidate = Path(text).expanduser()
            candidate = candidate.resolve() if candidate.is_absolute() else (Path.cwd() / candidate).resolve()
            if self.type == "path":
                if not candidate.is_file():
                    raise ValidationError(f"File not found for parameter '{self.name}': {text}")
            elif not candidate.is_dir():
                raise ValidationError(f"Directory not found for parameter '{self.name}': {text}")
            return str(candidate)
        return text


class ToolAdapter:
    """Base class for every external tool integration.

    Subclasses set metadata, declare parameters, build an argv list (never a
    shell string) and parse the process output.
    """

    name: str = ""
    category: str = "general"
    domain: str = "general"
    binary: str = ""
    library: Optional[str] = None
    description: str = ""
    risk: str = "low"
    timeout: int = 300
    parser: str = "text"
    cacheable: bool = True
    target_param: Optional[str] = None
    requires_approval: bool = False
    approval_action: str = "destructive_tool"
    enabled: bool = True
    extra_binaries: Tuple[str, ...] = ()
    extra_libraries: Tuple[str, ...] = ()

    def __init__(self, **overrides: Any) -> None:
        for key, value in overrides.items():
            if value is not None and hasattr(self, key):
                setattr(self, key, value)
        if self.risk not in RISK_LEVELS:
            raise ConfigurationError(f"Invalid risk level for tool '{self.name}': {self.risk}")

    # -- discovery --------------------------------------------------------
    def _resolve_binary(self) -> Optional[str]:
        if not self.binary:
            return None
        return shutil.which(self.binary)

    def _missing_libraries(self) -> List[str]:
        names = ([self.library] if self.library else []) + list(self.extra_libraries)
        return [n for n in names if n and importlib.util.find_spec(n) is None]

    def available(self) -> bool:
        if not self.enabled:
            return False
        if self._missing_libraries():
            return False
        if self.binary and not self._resolve_binary():
            return False
        return True

    def availability_detail(self) -> Dict[str, Any]:
        missing_binaries = [
            name
            for name in ([self.binary] if self.binary else []) + list(self.extra_binaries)
            if name and not shutil.which(name)
        ]
        missing = self._missing_libraries()
        hints = []
        if missing_binaries:
            hints.append(f"install binary: {', '.join(missing_binaries)}")
        if missing:
            hints.append(f"install python package: {', '.join(missing)}")
        return {
            "name": self.name,
            "domain": self.domain,
            "category": self.category,
            "description": self.description,
            "binary": self.binary,
            "available": self.available(),
            "enabled": self.enabled,
            "risk": self.risk,
            "requires_approval": self.requires_approval,
            "timeout": self.timeout,
            "cacheable": self.cacheable,
            "target_param": self.target_param,
            "missing": missing_binaries + missing,
            "hint": "; ".join(hints) or None,
        }

    # -- parameters -------------------------------------------------------
    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return ()

    @classmethod
    def specs_by_name(cls) -> Dict[str, ParameterSpec]:
        return {spec.name: spec for spec in cls.parameter_specs()}

    def validate_params(self, params: Mapping[str, Any]) -> Dict[str, Any]:
        """Validate and normalize parameters. Unknown keys are rejected."""
        specs = self.specs_by_name()
        if not specs and params:
            raise ValidationError(f"Tool '{self.name}' accepts no parameters")
        unknown = sorted(set(params) - set(specs))
        if unknown:
            raise ValidationError(
                f"Unknown parameters for tool '{self.name}': {', '.join(unknown)}",
                details={"allowed": sorted(specs)},
            )
        cleaned: Dict[str, Any] = {}
        for name, spec in specs.items():
            value = params.get(name, None)
            cleaned[name] = spec.validate(value)
        return cleaned

    # -- execution --------------------------------------------------------
    def build_command(self, params: Mapping[str, Any]) -> List[str]:  # pragma: no cover
        raise NotImplementedError

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        return {"text": result.stdout}

    def require_available(self) -> None:
        if not self.available():
            detail = self.availability_detail()
            raise ToolUnavailable(
                f"Tool '{self.name}' is not available in this environment",
                details={"missing": detail["missing"], "hint": detail["hint"]},
            )

    def metadata(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "category": self.category,
            "domain": self.domain,
            "description": self.description,
            "risk": self.risk,
            "timeout": self.timeout,
            "parser": self.parser,
            "available": self.available(),
            "parameters": [
                {
                    "name": spec.name,
                    "type": spec.type,
                    "required": spec.required,
                    "default": spec.default,
                    "description": spec.description,
                }
                for spec in self.parameter_specs()
            ],
        }


def apply_tool_config(adapter: ToolAdapter, entry: Mapping[str, Any]) -> ToolAdapter:
    """Apply registry metadata from tools.yaml to an adapter instance."""
    if not isinstance(entry, Mapping):
        raise ConfigurationError(f"Config for tool '{adapter.name}' must be a mapping")
    allowed = {
        "category", "domain", "binary", "library", "description", "risk", "timeout",
        "parser", "cacheable", "target_param", "requires_approval", "approval_action",
        "enabled", "extra_binaries", "extra_libraries",
    }
    unknown = set(entry) - allowed - {"parameters"}
    if unknown:
        raise ConfigurationError(
            f"Unknown keys for tool '{adapter.name}': {', '.join(sorted(unknown))}"
        )
    if "timeout" in entry:
        if not isinstance(entry["timeout"], int) or entry["timeout"] < 1:
            raise ConfigurationError(f"timeout for '{adapter.name}' must be a positive integer")
        adapter.timeout = entry["timeout"]
    if "risk" in entry:
        if entry["risk"] not in RISK_LEVELS:
            raise ConfigurationError(f"Invalid risk for tool '{adapter.name}'")
        adapter.risk = entry["risk"]
    adapter.requires_approval = bool(
        entry.get("requires_approval", adapter.requires_approval or adapter.risk in ("high", "critical"))
    )
    for key in ("category", "domain", "binary", "library", "description", "parser", "target_param",
                "approval_action"):
        if key in entry:
            setattr(adapter, key, entry[key])
    if "cacheable" in entry:
        adapter.cacheable = bool(entry["cacheable"])
    if "enabled" in entry:
        adapter.enabled = bool(entry["enabled"])

    declared = entry.get("parameters") or []
    if declared:
        specs = adapter.specs_by_name()
        if not specs:
            raise ConfigurationError(f"Tool '{adapter.name}' declares parameters but has no specs")
        unknown_params = [p.get("name") for p in declared if p.get("name") not in specs]
        if unknown_params:
            raise ConfigurationError(
                f"tools.yaml declares unknown parameters for '{adapter.name}': "
                f"{', '.join(str(p) for p in unknown_params)}"
            )
    return adapter
