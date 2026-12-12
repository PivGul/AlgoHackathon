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
    import pandas as pd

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

# суперсвечи AlgoPack (tradestats): маппинг в стандартную схему OHLCV
_SUPER_CANDLE_MAP: dict[str, str] = {
    "pr_open": "open",
    "pr_high": "high",
    "pr_low": "low",
    "pr_close": "close",
    "vol": "volume",
    "val": "value",
    # аналитика потока сохраняется как есть (фичи смотрят имена ниже)
    "pr_vwap": "pr_vwap",
    "pr_vwap_b": "pr_vwap_b",
    "pr_vwap_s": "pr_vwap_s",
    "pr_std": "pr_std",
    "pr_change": "pr_change",
    "trades": "trades",
    "trades_b": "trades_b",
    "trades_s": "trades_s",
    "vol_b": "vol_b",
    "vol_s": "vol_s",
    "val_b": "val_b",
    "val_s": "val_s",
    "disb": "disb",
}

_ANON_COL = "SYSTIME"


def _standardize_supercandel(raw: pd.DataFrame) -> pd.DataFrame:
    """tradestats CSV Мосбиржи → стандартная схема (timestamp/ticker/OHLCV + аналитика)."""
    unknown = [c for c in ("pr_open", "pr_close", "disb") if c not in raw.columns]
    if unknown:
        raise ValueError(
            f"ahdata: колонки суперсвечей не найдены ({unknown}). Формат архива изменился?"
        )
    import pandas as pd

    times = raw.get("tradetime", "00:00")
    ts = pd.to_datetime(raw["tradedate"].astype(str) + " " + times.astype(str))
    out = pd.DataFrame({"timestamp": ts, "ticker": raw["ticker"]})
    for src, dst in _SUPER_CANDLE_MAP.items():
        if src in raw.columns:
            out[dst] = pd.to_numeric(raw[src], errors="coerce")
    if "volume" not in out.columns:
        raise ValueError("ahdata: в суперсвечах нет объёма (vol)")
    return out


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
        frames_raw = [read_archive(f) for f in files]
        is_supercandel = all("pr_close" in f.columns for f in frames_raw)
        if is_supercandel:
            data = pd.concat(
                [_standardize_supercandel(r) for r in frames_raw],
                ignore_index=True,
            )
            data = data.drop(columns=[c for c in (_ANON_COL,) if c in data.columns])
        else:
            raw = pd.concat(frames_raw, ignore_index=True)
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

