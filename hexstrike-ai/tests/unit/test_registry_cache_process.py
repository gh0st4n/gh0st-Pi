import sys

import pytest

from core.exceptions import RegistrationError
from core.registry import Registry, ToolRegistry
from services.cache import TTLCache
from services.process_manager import ProcessManager


def test_registry_rejects_duplicates_and_unknown_names():
    registry = Registry("thing")
    registry.register("a", {"value": 1})
    assert registry.get("a") == {"value": 1}
    assert "a" in registry
    with pytest.raises(RegistrationError):
        registry.register("a", {"value": 2})
    registry.register("a", {"value": 3}, replace=True)
    assert registry.get("a") == {"value": 3}
    with pytest.raises(Exception):
        registry.get("missing")


def test_tool_registry_uses_adapter_name():
    class Adapter:
        name = "demo"

    registry = ToolRegistry()
    registry.register_tool(Adapter())
    assert registry.names() == ["demo"]


def test_cache_hit_miss_eviction_and_copy_isolation():
    cache = TTLCache(ttl=60, max_entries=2)
    key = TTLCache.make_key("tool", {"target": "x"})
    assert cache.get(key) is None
    cache.set(key, {"stdout": "value"})
    first = cache.get(key)
    assert first == {"stdout": "value"}
    first["stdout"] = "mutated"
    assert cache.get(key)["stdout"] == "value"
    cache.set("b", 1)
    cache.set("c", 2)
    assert cache.get(key) is None
    stats = cache.stats()
    assert stats["entries"] == 2
    assert stats["evictions"] >= 1


def test_cache_disabled_stores_nothing():
    cache = TTLCache(enabled=False)
    cache.set("a", 1)
    assert cache.get("a") is None


def test_process_manager_runs_without_shell():
    manager = ProcessManager(default_timeout=30)
    result = manager.run([sys.executable, "-c", "print('hello hexstrike')"])
    assert result.success
    assert result.stdout.strip() == "hello hexstrike"
    assert result.argv[0] == sys.executable


def test_process_manager_timeout_kills_process():
    manager = ProcessManager(default_timeout=30)
    result = manager.run([sys.executable, "-c", "import time; time.sleep(5)"], timeout=1)
    assert result.timed_out is True
    assert result.success is False


def test_process_manager_rejects_null_byte():
    manager = ProcessManager()
    with pytest.raises(Exception):
        manager.run(["echo", "bad\x00arg"])
