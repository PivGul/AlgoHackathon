"""База для плагинов источников данных.

Единый контракт: fetch → стандартизованный DataFrame.

Стандартная схема OHLCV:
    timestamp  — pandas Timestamp (время Мосбиржи, Europe/Moscow, наивное или aware)
    ticker     — str
    open/high/low/close — float
    volume     — float
    secid      — str|None (для фьючерсов — код серии, по нему восстанавливаются роллы)
Все прочие колонки — дополнительные аналитические поля суперсвечей.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    import pandas as pd

_REQUIRED = ("timestamp", "ticker", "open", "high", "low", "close", "volume")


class StandardSchemaError(ValueError):
    """Источник вернул данные, не соответствующие стандартной схеме."""


def validate_standard(df: pd.DataFrame) -> None:
    missing = [c for c in _REQUIRED if c not in getattr(df, "columns", ())]
    if missing:
        msg = f"Стандартная схема: отсутствуют колонки {missing}"
        raise StandardSchemaError(msg)


def standardize(
    df: pd.DataFrame,
    column_map: Iterable[tuple[str, str]],
    extra: list[str] | None = None,
) -> pd.DataFrame:
    """Переименовать колонки источника в стандартную схему.

    column_map: пары (колонка источника -> стандартное имя).
    extra: дополнительные колонки, которые сохраняются как есть.
    """

    out = df.rename(columns={s: d for s, d in column_map})
    cols = list(_REQUIRED) + list(extra or [])
    unknown = [c for c in cols if c not in out.columns]
    if unknown:
        msg = f"Стандартизация: не найдены колонки источника {unknown}"
        raise StandardSchemaError(msg)
    return out[cols]


@dataclass
class FetchParams:
    """Параметры загрузки данных конкретного источника."""


@dataclass
class FetchResult:
    data: pd.DataFrame
    extra: dict[str, pd.DataFrame] = field(default_factory=dict)  # аналитика суперсвечей


@runtime_checkable
class DataSource(Protocol):
    """Плагин источника. Новый источник — один класс без правки ядра."""

    name: str

    def fetch(
        self,
        tickers: list[str],
        tf: str,
        start: str,
        end: str | None,
        datasets: list[str],
    ) -> FetchResult:
        """Загрузить данные и вернуть стандартизованный FetchResult."""
        ...
