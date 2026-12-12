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
    if "asset_code" in raw.columns:
        # фьючерсы: стандартный ticker = базовый актив, secid = контракт (роллы)
        ticker_col = raw["asset_code"].fillna(raw["ticker"])
        secid = raw["ticker"]
    else:
        ticker_col = raw["ticker"]
        secid = pd.Series(pd.NA, index=raw.index, dtype=object)
    out = pd.DataFrame({"timestamp": ts, "ticker": ticker_col, "secid": secid})
    for src, dst in _SUPER_CANDLE_MAP.items():
        if src in raw.columns:
            out[dst] = pd.to_numeric(raw[src], errors="coerce")
    for extra_col in ("im", "oi_open", "oi_high", "oi_low", "oi_close"):
        if extra_col in raw.columns:
            out[extra_col] = pd.to_numeric(raw[extra_col], errors="coerce")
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
        wanted = ["tradedate", "tradetime", "ticker", "asset_code", "pr_open", "pr_high",
                  "pr_low", "pr_close", "vol", "val", "trades", "pr_vwap", "disb",
                  "pr_vwap_b", "pr_vwap_s", "pr_std", "pr_change", "trades_b", "trades_s",
                  "vol_b", "vol_s", "val_b", "val_s", "im", "oi_open", "oi_high",
                  "oi_low", "oi_close"]
        # фильтруем каждый файл сразу: полные фьючерсные фреймы не держим в памяти
        parts = []
        for f in files:
            raw = read_archive(f, usecols=wanted)
            if "pr_close" not in raw.columns:
                raise ValueError(
                    f"{f.name}: это не суперсвечи (нет pr_close); укажите формат архива"
                )
            std = _standardize_supercandel(raw)
            std = std.drop(columns=[c for c in (_ANON_COL,) if c in std.columns])
            del raw
            if tickers:
                std = std[std["ticker"].isin(tickers)]
            std["timestamp"] = pd.to_datetime(std["timestamp"])
            has_secid = std["secid"].notna().any()
            if has_secid and std["timestamp"].duplicated().any():
                # FORTS: несколько контрактов в одну метку. Оставляем ДОМИНАНТНЫЙ
                # контракт на день (суммарный объём) — иначе смешанные ОИ/цены.
                # Доминант считаем по полному дню ДО фильтра start/end.
                day = std["timestamp"].dt.floor("D")
                day_vol = std.assign(_day=day).groupby(["_day", "ticker", "secid"])[
                    "volume"
                ].sum()
                dom = day_vol.groupby(level=["_day", "ticker"]).idxmax().map(lambda t: t[2])
                std = std.assign(_day=day).merge(
                    dom.rename("_dom"),
                    left_on=["_day", "ticker"], how="left", right_index=True,
                )
                std = std[std["secid"] == std["_dom"]].drop(columns=["_day", "_dom"])
                std = std.sort_values(["timestamp", "ticker"]).reset_index(drop=True)
            if start:
                tz = std["timestamp"].dt.tz
                std = std[std["timestamp"] >= pd.Timestamp(start, tz=tz or None)]
            if end:
                tz = std["timestamp"].dt.tz
                hi = pd.Timestamp(end, tz=tz or None) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
                std = std[std["timestamp"] <= hi]
            if len(std):
                parts.append(std.reset_index(drop=True))
        data = pd.DataFrame() if not parts else pd.concat(parts, ignore_index=True)
        validate_standard(data)
        if data.empty:
            raise ValueError(f"AhDataDS: после фильтра по {tickers} {start}..{end or '—'} пусто")
        return FetchResult(data=data.reset_index(drop=True))

