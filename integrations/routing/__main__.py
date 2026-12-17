"""Standalone entry: python3 -m integrations.routing <status|explain|test>."""

from __future__ import annotations

from integrations.cli.main import main


if __name__ == "__main__":
    raise SystemExit(main(["routing", *__import__("sys").argv[1:]]))
