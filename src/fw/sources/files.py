"""Источник локальных файлов: CSV / parquet."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

    from fw.sources.base import FetchResult

_ALIASES: dict[str, str] = {
    "time": "timestamp",
    "date": "timestamp",
    "datetime": "timestamp",
    "dt": "timestamp",
    "secid": "ticker",
    "security": "ticker",
    "asset": "ticker",
}
_STD = ("timestamp", "ticker", "open", "high", "low", "close", "volume")


class FilesDS:
    """Локальные файлы. path — CSV или parquet; допускаются алиасы колонок
    (time/date -> timestamp, secid/asset -> ticker)."""

    name = "files"

    def fetch(
        self,
        tickers: list[str],
        tf: str,
        start: str,
        end: str | None = None,
        datasets: list[str] | None = None,
        path: str | None = None,
    ) -> FetchResult:
        from fw.sources.base import FetchResult, validate_standard

        if not path:
            raise ValueError("FilesDS: требуется path")
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Файл данных не найден: {p.resolve()}")

        raw = self._read(p)
        columns = list(raw.columns)
        rename: dict[str, str] = {}
        for c in columns:
            target = _ALIASES.get(c, c)
            rename[c] = target
        data = raw.rename(columns=rename)
        validate_standard(data)
        if tickers and not (set(tickers) & set(data["ticker"].unique())):
            got = sorted(set(data["ticker"].unique()))[:20]
            msg = f"FilesDS: в {p.name} нет ни одного из тикеров {tickers}; есть: {got}"
            raise ValueError(msg)
        return FetchResult(data=data)

    @staticmethod
    def _read(p: Path) -> pd.DataFrame:
        if p.suffix.lower() in (".parquet", ".pq"):
            return pd.read_parquet(p)
        return pd.read_csv(p)


import pandas as pd
