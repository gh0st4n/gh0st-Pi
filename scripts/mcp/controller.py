#!/usr/bin/env python3
"""Entry point tipis untuk MCP Controller.

Semua logika ada di integrations/mcp; skrip ini hanya meneruskan argumen.
Contoh:
  scripts/mcp/controller.py list
  scripts/mcp/controller.py test hexstrike
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.cli.main import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(["mcp", *sys.argv[1:]]))
