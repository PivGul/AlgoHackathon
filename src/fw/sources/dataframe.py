"""Источник «DataFrame из кода»: данные передаются в момент вызова."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

    from fw.sources.base import FetchResult


class DataFrameDS:
    """Обёртка над готовым DataFrame (для Python API и тестов).

    Использование: ds = DataFrameDS(df); ds.fetch(...) вернёт стандартизованные
    данные, отфильтрованные по tickers/периоду.
    """

    name = "dataframe"

    def __init__(self, df: pd.DataFrame) -> None:
        self._df = df.copy()

    def fetch(
        self,
        tickers: list[str],
        tf: str,
        start: str,
        end: str | None = None,
        datasets: list[str] | None = None,
    ) -> FetchResult:
        from fw.sources.base import FetchResult, validate_standard

        data = self._df.copy()
        data["timestamp"] = pd.to_datetime(data["timestamp"])
        validate_standard(data)
        if tickers:
            data = data[data["ticker"].isin(tickers)]
        tz = data["timestamp"].dt.tz
        lo = pd.Timestamp(start, tz=tz or None)
        mask = data["timestamp"] >= lo
        if end:
            hi = pd.Timestamp(end, tz=tz or None) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
            mask &= data["timestamp"] <= hi
        data = data[mask]
        if data.empty:
            msg = f"DataFrameDS: после фильтра по {tickers} {start}..{end or '—'} пусто"
            raise ValueError(msg)
        return FetchResult(data=data.reset_index(drop=True))


import pandas as pd
