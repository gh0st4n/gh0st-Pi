"""Adapter discovery: builds the tool registry from code plus tools.yaml."""

from __future__ import annotations

import logging
from typing import Dict, Optional, Type

from config import load_yaml
from core.exceptions import ConfigurationError
from core.registry import ToolRegistry
from integrations.base import ToolAdapter, apply_tool_config
from integrations.binutils import BinwalkAdapter, ChecksecAdapter, ObjdumpAdapter, StringsAdapter
from integrations.ffuf import FfufAdapter
from integrations.gdb import GdbAdapter
from integrations.ghidra import GhidraAdapter
from integrations.nmap import NmapAdapter
from integrations.nuclei import NucleiAdapter
from integrations.pwntools import PwntoolsAdapter
from integrations.radare2 import Radare2Adapter
from integrations.subfinder import SubfinderAdapter
from integrations.symbolic import AngrAdapter

ADAPTER_CLASSES: Dict[str, Type[ToolAdapter]] = {
    cls.name: cls
    for cls in (
        NmapAdapter,
        NucleiAdapter,
        FfufAdapter,
        SubfinderAdapter,
        Radare2Adapter,
        GhidraAdapter,
        GdbAdapter,
        PwntoolsAdapter,
        StringsAdapter,
        ObjdumpAdapter,
        BinwalkAdapter,
        ChecksecAdapter,
        AngrAdapter,
    )
}

logger = logging.getLogger("hexstrike.integrations")


def build_tool_registry(settings, *, config: Optional[dict] = None) -> ToolRegistry:
    """Create adapters and apply YAML metadata.

    YAML entries without a code adapter are skipped with a warning so that a
    registry file can describe tools before an adapter exists.
    """
    registry = ToolRegistry()
    document = config if config is not None else load_yaml(settings.tools_config)
    entries = (document or {}).get("tools", {}) or {}
    if not isinstance(entries, dict):
        raise ConfigurationError("tools.yaml must contain a 'tools' mapping")

    for name, entry in entries.items():
        adapter_cls = ADAPTER_CLASSES.get(name)
        if adapter_cls is None:
            logger.warning(
                "tool_adapter_missing",
                extra={"event": "tool_adapter_missing", "tool": name},
            )
            continue
        adapter = apply_tool_config(adapter_cls(), entry)
        registry.register_tool(adapter)

    for name, adapter_cls in ADAPTER_CLASSES.items():
        if not registry.has(name):
            registry.register_tool(adapter_cls())
    return registry
