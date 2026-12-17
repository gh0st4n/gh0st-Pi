"""Standalone entry: python3 -m integrations.mcp <list|status|...>."""

from __future__ import annotations

from integrations.cli.main import main


if __name__ == "__main__":
    raise SystemExit(main(["mcp", *__import__("sys").argv[1:]]))
