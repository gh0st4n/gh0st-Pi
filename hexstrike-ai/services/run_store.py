"""In memory store of analysis runs, bounded by size and time."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Any, Dict, List, Optional

from core.context import AnalysisContext


class RunStore:
    def __init__(self, max_entries: int = 100, ttl: int = 3600) -> None:
        self.max_entries = max(1, int(max_entries))
        self.ttl = max(60, int(ttl))
        self._items: "OrderedDict[str, tuple[float, AnalysisContext]]" = OrderedDict()
        self._lock = threading.RLock()

    def save(self, context: AnalysisContext) -> str:
        with self._lock:
            self._items[context.run_id] = (time.time() + self.ttl, context)
            self._items.move_to_end(context.run_id)
            while len(self._items) > self.max_entries:
                self._items.popitem(last=False)
        return context.run_id

    def get(self, run_id: str) -> Optional[AnalysisContext]:
        with self._lock:
            entry = self._items.get(run_id)
            if entry is None:
                return None
            expires_at, context = entry
            if expires_at < time.time():
                self._items.pop(run_id, None)
                return None
            self._items.move_to_end(run_id)
            return context

    def summaries(self) -> List[Dict[str, Any]]:
        now = time.time()
        with self._lock:
            for run_id in [k for k, (exp, _) in self._items.items() if exp < now]:
                self._items.pop(run_id, None)
            return [
                {
                    "run_id": ctx.run_id,
                    "target": ctx.target,
                    "started_at": ctx.started_at.isoformat(timespec="seconds"),
                    "findings": len(ctx.findings),
                }
                for _, ctx in self._items.values()
            ]

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def __len__(self) -> int:
        return len(self._items)
