"""Ресемпл OHLCV на старший таймфрейм без утечки будущего (инвариант 4).

Метка бара — НАЧАЛО окна (left label), bar_end — конец окна. Стратегия и
фичи, читающие строку с меткой t, видят только агрегаты по внутрим барам,
а выравнивание старшего ТФ (MultiData.with_higher_tf) отдаёт их лишь после
bar_end — то есть данные будущего не проявляются.
"""

from __future__ import annotations

import re

import pandas as pd

_REQUIRED = ("timestamp", "ticker", "open", "high", "low", "close", "volume")


def parse_tf(tf: str) -> pd.Timedelta:
    """Парсить таймфрейм вида 1min/10min/1h/4h/1D/1W/1M/4Q -> pd.Timedelta.

    Месяц/квартал аппроксимируются фиксированной длиной ТЛЬКО для детекции
    пропусков; ресемпл для них использует календарные частоты pandas.
    """
    s = str(tf).strip()
    m = re.fullmatch(r"(\d+)(min|h|D|W|M|Q)", s)
    if not m:
        msg = (
            f"Не удалось разобрать таймфрейм '{tf}'. "
            "Ожидается <число><min|h|D|W|M|Q>, например 1min, 10min, 1h, 4h, 1D, 1W, 1M"
        )
        raise ValueError(msg)
    n, unit = int(m.group(1)), m.group(2)
    if n <= 0:
        msg = f"Таймфрейм '{tf}': число должно быть > 0"
        raise ValueError(msg)
    day_len = {"min": 1 / (24 * 60), "h": 1 / 24, "D": 1.0, "W": 7.0, "M": 30.0, "Q": 91.25}
    return pd.Timedelta(days=day_len[unit] * n)


def parse_tf_freq(tf: str) -> str:
    """Частота pandas для ресемплa: h->H, min->T, D->D, W->W, M->MS, Q->QS."""
    s = str(tf).strip()
    m = re.fullmatch(r"(\d+)(min|h|D|W|M|Q)", s)
    if not m:
        msg = f"Не удалось разобрать таймфрейм '{tf}'"
        raise ValueError(msg)
    n, unit = m.group(1), m.group(2)
    letter = {"min": "min", "h": "h", "D": "D", "W": "W", "M": "MS", "Q": "QS"}[unit]
    return f"{n}{letter}"


def _calendar_offset(tf: str) -> pd.DateOffset | None:
    """Календарное смещение для М/К (для bar_end), иначе None."""
    s = str(tf).strip()
    m = re.fullmatch(r"(\d+)(M|Q)", s)
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    return pd.DateOffset(months=n * (3 if unit == "Q" else 1))


def resample_ohlcv(df: pd.DataFrame, target_tf: str) -> pd.DataFrame:
    """Агрегировать мульти-инструментные OHLCV на target_tf.

    Открытие/закрытие — first/last по времени, high/low — max/min, объём —
    сумма. Пустые окна отбрасываются. Только на СТАРШИЙ таймфрейм.
    """
    missing = [c for c in _REQUIRED if c not in df.columns]
    if missing:
        msg = f"Ресемпл: в данных нет колонок {missing}"
        raise ValueError(msg)
    out = df.copy()
    out["timestamp"] = pd.to_datetime(out["timestamp"])
    target = parse_tf(target_tf)
    freq = parse_tf_freq(target_tf)
    offset = _calendar_offset(target_tf)

    parts: list[pd.DataFrame] = []
    for ticker, g in out.groupby("ticker", sort=False):
        g = g.sort_values("timestamp")
        base = g["timestamp"].diff().median()
        if base is not None and pd.notna(base) and target <= base:
            msg = (
                f"Ресемпл {ticker}: target {target_tf} <= базовый таймфрейм данных "
                f"({pd.Timedelta(base)}). Ресемпл допускается только на старший ТФ."
            )
            raise ValueError(msg)
        EXTRA_AGG = {
            "value": "sum", "val_b": "sum", "val_s": "sum", "vol_b": "sum",
            "vol_s": "sum", "trades": "sum", "trades_b": "sum", "trades_s": "sum",
            "disb": "mean", "pr_vwap": "mean", "pr_vwap_b": "mean",
            "pr_vwap_s": "mean", "pr_std": "mean", "im": "mean",
            "oi_open": "first", "oi_high": "max", "oi_low": "min",
            "oi_close": "last",
        }
        agg_map = {"open": "first", "high": "max", "low": "min", "close": "last",
                   "volume": "sum"}
        agg_map.update({c: fn for c, fn in EXTRA_AGG.items() if c in g.columns})
        agg = g.resample(freq, on="timestamp", label="left", closed="left").agg(agg_map)
        agg = agg.dropna(subset=["open", "high", "low", "close"], how="any")
        if offset is not None:
            bar_end = agg.index + offset
        else:
            bar_end = agg.index + target
        part = agg.reset_index()
        part["ticker"] = ticker
        part["bar_end"] = pd.DatetimeIndex(bar_end)
        parts.append(part)
    if not parts:
        msg = "Ресемпл: нет данных для агрегации"
        raise ValueError(msg)
    keep = ["timestamp", "ticker", "open", "high", "low", "close", "volume"]
    keep += [c for c in parts[0].columns if c not in keep and c != "bar_end"]
    result = pd.concat(parts, ignore_index=True)[keep]
    return result.sort_values(["timestamp", "ticker"]).reset_index(drop=True)
