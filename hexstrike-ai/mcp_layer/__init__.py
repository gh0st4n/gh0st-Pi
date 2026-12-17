"""MCP interface package. Importing it does not require the mcp dependency."""

from mcp_layer.client import PlatformClient

__all__ = ["PlatformClient"]
