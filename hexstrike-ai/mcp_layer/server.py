"""FastMCP server for the modular platform."""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any, List, Optional

from mcp_layer.client import PlatformClient
from mcp_layer.tools.platform_tools import register_platform_tools


def build_server(
    server_url: Optional[str] = None,
    *,
    api_token: Optional[str] = None,
    approval_token: Optional[str] = None,
) -> Any:
    """Create the FastMCP server. FastMCP is imported lazily."""
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise RuntimeError(
            "The 'mcp' package is required for the MCP server. Install it with "
            "'pip install mcp' (see requirements.txt)."
        ) from exc

    client = PlatformClient(server_url, api_token=api_token, approval_token=approval_token)
    server = FastMCP("hexstrike-ai-modular")
    register_platform_tools(server, client)
    return server


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="HexStrike AI modular MCP server")
    parser.add_argument("--server", default=os.environ.get("HEXSTRIKE_SERVER_URL", "http://127.0.0.1:8888"),
                        help="Base URL of the HexStrike platform API")
    parser.add_argument("--api-token", default=os.environ.get("HEXSTRIKE_API_TOKEN"))
    parser.add_argument("--approval-token", default=os.environ.get("HEXSTRIKE_APPROVAL_TOKEN"))
    args = parser.parse_args(argv)
    try:
        server = build_server(args.server, api_token=args.api_token,
                              approval_token=args.approval_token)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
