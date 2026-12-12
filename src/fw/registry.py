"""Универсальный реестр: источники, стратегии, фичи, метрики вердикта.

Реестр позволяет расширять фреймворк без правки ядра: новый источник,
стратегия или метрика добавляются одним классом/функцией с декоратором.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Generic, TypeVar

T = TypeVar("T")


class Registry(Generic[T]):
    """Имя -> объект. Имена case-insensitive для удобства CLI."""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self._items: dict[str, T] = {}

    def register(self, name: str) -> Callable[[T], T]:
        def deco(obj: T) -> T:
            key = name.lower()
            if key in self._items:
                msg = f"{self.kind}: '{name}' уже зарегистрирован"
                raise ValueError(msg)
            self._items[key] = obj
            return obj

        return deco

    def get(self, name: str) -> T:
        key = name.lower()
        if key not in self._items:
            known = ", ".join(sorted(self._items)) or "(пусто)"
            msg = f"{self.kind}: '{name}' не найден. Доступно: {known}"
            raise ValueError(msg)
        return self._items[key]

    def is_registered(self, name: str) -> bool:
        return name.lower() in self._items

    def names(self) -> list[str]:
        return sorted(self._items)

    def __contains__(self, name: str) -> bool:
        return self.is_registered(name)
