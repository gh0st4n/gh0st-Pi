import sys
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import Settings  # noqa: E402
from core.bootstrap import build_platform  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def settings(tmp_path):
    return replace(
        Settings(),
        data_dir=tmp_path / "data",
        require_approval=False,
        cache_enabled=False,
        log_level="ERROR",
    )


@pytest.fixture
def platform(settings):
    return build_platform(settings)


@pytest.fixture
def fixture_text():
    def read(name: str) -> str:
        return (FIXTURES / name).read_text(encoding="utf-8")

    return read
