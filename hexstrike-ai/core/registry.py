"""Small typed registries for tools and domain modules."""

from __future__ import annotations

from typing import Dict, Generic, Iterator, List, Optional, TypeVar

from core.exceptions import RegistrationError

T = TypeVar("T")


class Registry(Generic[T]):
    """Ordered name to object registry with duplicate protection."""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self._items: Dict[str, T] = {}

    def register(self, key: str, item: T, *, replace: bool = False) -> T:
        key = (key or "").strip()
        if not key:
            raise RegistrationError(f"{self.kind} name must not be empty")
        if key in self._items and not replace:
            raise RegistrationError(f"{self.kind} '{key}' is already registered")
        self._items[key] = item
        return item

    def get(self, key: str) -> T:
        item = self._items.get(key)
        if item is None:
            from core.exceptions import LookupError_

            raise LookupError_(f"Unknown {self.kind}: {key}")
        return item

    def find(self, key: str) -> Optional[T]:
        return self._items.get(key)

    def has(self, key: str) -> bool:
        return key in self._items

    def names(self) -> List[str]:
        return list(self._items)

    def items(self) -> List[T]:
        return list(self._items.values())

    def pairs(self):
        return self._items.items()

    def __len__(self) -> int:
        return len(self._items)

    def __contains__(self, key: object) -> bool:
        return key in self._items

    def __iter__(self) -> Iterator[T]:
        return iter(self._items.values())


class ToolRegistry(Registry):
    def __init__(self) -> None:
        super().__init__("tool")

    def register_tool(self, adapter) -> object:
        return self.register(adapter.name, adapter)


class ModuleRegistry(Registry):
    def __init__(self) -> None:
        super().__init__("module")

    def register_module(self, module) -> object:
        return self.register(module.name, module)
