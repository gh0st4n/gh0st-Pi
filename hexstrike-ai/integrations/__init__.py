"""External tool integrations. Each adapter owns command building and parsing."""

from integrations.base import ParameterSpec, ToolAdapter
from integrations.loader import ADAPTER_CLASSES, build_tool_registry

__all__ = ["ADAPTER_CLASSES", "ParameterSpec", "ToolAdapter", "build_tool_registry"]
