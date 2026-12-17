#!/usr/bin/env python3
"""Entry point tipis untuk shared Task Router.

Semua logika ada di integrations/routing; skrip ini hanya meneruskan argumen.
Contoh:
  scripts/routing/task_router.py explain --local-only "tulis shell script"
  scripts/routing/task_router.py test "halo"
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.cli.main import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(["routing", *sys.argv[1:]]))
