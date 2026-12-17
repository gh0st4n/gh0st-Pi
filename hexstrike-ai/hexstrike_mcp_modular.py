#!/usr/bin/env python3
"""Launcher for the modular HexStrike MCP server.

The platform API must be running first, for example:
    python3 -m api.app --port 8888
    python3 hexstrike_mcp_modular.py --server http://127.0.0.1:8888

The legacy hexstrike_mcp.py entrypoint is unchanged.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mcp_layer.server import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
