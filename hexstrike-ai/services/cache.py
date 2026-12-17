"""Thread safe TTL cache for tool results."""

from __future__ import annotations

import copy
import hashlib
import json
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, Optional


class TTLCache:
    """Least recently used cache with per entry expiry."""

    def __init__(self, ttl: int = 900, max_entries: int = 512, enabled: bool = True) -> None:
        self.ttl = max(0, int(ttl))
        self.max_entries = max(1, int(max_entries))
        self.enabled = bool(enabled)
        self._store: "OrderedDict[str, tuple[float, Any]]" = OrderedDict()
        self._lock = threading.RLock()
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    @staticmethod
    def make_key(*parts: Any) -> str:
        payload = json.dumps(parts, sort_keys=True, default=str)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def get(self, key: str, default: Optional[Any] = None) -> Any:
        if not self.enabled:
            return default
        now = time.time()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return default
            expires_at, value = entry
            if expires_at < now:
                self._store.pop(key, None)
                self._misses += 1
                return default
            self._store.move_to_end(key)
            self._hits += 1
            return copy.deepcopy(value)

    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        if not self.enabled:
            return
        lifetime = self.ttl if ttl is None else max(0, int(ttl))
        if lifetime == 0:
            return
        with self._lock:
            self._store[key] = (time.time() + lifetime, copy.deepcopy(value))
            self._store.move_to_end(key)
            while len(self._store) > self.max_entries:
                self._store.popitem(last=False)
                self._evictions += 1

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            total = self._hits + self._misses
            return {
                "enabled": self.enabled,
                "entries": len(self._store),
                "max_entries": self.max_entries,
                "ttl_seconds": self.ttl,
                "hits": self._hits,
                "misses": self._misses,
                "evictions": self._evictions,
                "hit_rate": round(self._hits / total, 3) if total else 0.0,
            }
