"""AhDataDS: источник «архив ahdata.ru».

Пока пользователь уточнит состав архивов, источник работает в режиме
«скачанный архив»: path — файл .csv/.csv.gz/.zip (или каталог с ними).
Скачивание — AhDataClient (см. fw/sources/ahdata.py), оно отдельно,
чтобы отправку ключа на ahdata.ru выполнял человек осознанно.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:

    from fw.sources.base import FetchResult

_ALIASES: dict[str, str] = {
    "time": "timestamp",
    "date": "timestamp",
    "datetime": "timestamp",
    "dt": "timestamp",
    "begin": "timestamp",
    "secid": "ticker",
    "security": "ticker",
    "ticker": "ticker",
}


class AhDataDS:
    """Источник архивов ahdata.ru. datasets не играет роли — из файла берётся всё."""

    name = "ahdata"

    def fetch(
        self,
        tickers: list[str],
        tf: str,
        start: str,
        end: str | None = None,
        datasets: list[str] | None = None,
        path: str | None = None,
    ) -> FetchResult:
        import pandas as pd

        from fw.sources.ahdata_files import read_archive
        from fw.sources.base import FetchResult, validate_standard

        if not path:
            raise ValueError(
                "AhDataDS: требуется path — путь к скачанному архиву "
                "(.csv/.csv.gz/.zip) или каталогу с архивами. "
                "Скачивание: fw.sources.ahdata.AhDataClient."
            )
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Архив ahdata не найден: {p.resolve()}")
        files = [p] if p.is_file() else sorted(
            q for q in p.iterdir() if q.suffix.lower() in (".csv", ".gz", ".zip")
        )
        if not files:
            raise ValueError(f"В {p.resolve()} нет архивов CSV/gz/zip")
        raw = pd.concat([read_archive(f) for f in files], ignore_index=True)
        rename = {c: _ALIASES.get(c, c) for c in raw.columns}
        data = raw.rename(columns=rename)
        validate_standard(data)
        if tickers:
            data = data[data["ticker"].isin(tickers)]
        data["timestamp"] = pd.to_datetime(data["timestamp"])
        if start:
            tz = data["timestamp"].dt.tz
            data = data[data["timestamp"] >= pd.Timestamp(start, tz=tz or None)]
        if end:
            tz = data["timestamp"].dt.tz
            hi = pd.Timestamp(end, tz=tz or None) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
            data = data[data["timestamp"] <= hi]
        if data.empty:
            raise ValueError(f"AhDataDS: после фильтра по {tickers} {start}..{end or '—'} пусто")
        return FetchResult(data=data.reset_index(drop=True))

