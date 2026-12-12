"""Качество данных: детект и отчёт, БЕЗ молчаливых починок (инвариант 7).

Проблемы (дубликаты, пропуски, нулевой объём, порядок меток, часовой пояс,
bad prices) фиксируются и попадают в manifest.json -> в ноутбук исследования.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import pandas as pd

from fw.data.resample import parse_tf

logger = logging.getLogger("fw.data")

_REQUIRED = ("timestamp", "ticker", "open", "high", "low", "close", "volume")
_MAX_PROBLEMS = 50  # в отчёт идут первые N; счётчик остаётся полным


@dataclass
class QualityReport:
    """Список проблем. Каждая — словарь kind/detail (+ счётчики)."""

    problems: list[dict[str, str]] = field(default_factory=list)

    def add(self, kind: str, detail: str, **info: int | float) -> None:
        entry: dict[str, str] = {"kind": kind, "detail": detail}
        for k, v in info.items():
            entry[f"n_{k}"] = str(v)
        self.problems.append(entry)

    def to_report(self) -> dict[str, object]:
        return {"n_problems": len(self.problems), "problems": list(self.problems)}


def _infer_step(ts: pd.Series) -> pd.Timedelta | None:
    if len(ts) < 2:
        return None
    diffs = pd.to_datetime(ts.sort_values()).diff().dropna()
    diffs = diffs[diffs > pd.Timedelta(0)]
    return diffs.median() if len(diffs) else None


def check_quality(df: pd.DataFrame, tf: str = "") -> QualityReport:
    """Проверить стандартный фрейм. tf — заявленный таймфрейм данных;
    пустая строка -> шаг оценивается из данных (файлы без известного ТФ)."""
    missing = [c for c in _REQUIRED if c not in df.columns]
    if missing:
        msg = f"Качество: в данных нет колонок {missing}"
        raise ValueError(msg)
    if df.empty:
        q = QualityReport()
        q.add("empty", "фрейм данных пуст")
        return q

    q = QualityReport()
    ts = pd.to_datetime(df["timestamp"])

    # 1) часовой пояс: стандарт — наивные метки (время Мосбиржи)
    tz_kinds = set("aware" if getattr(d, "tzinfo", None) is not None else "naive" for d in ts)
    if tz_kinds == {"aware"}:
        q.add("timezone", "все метки aware — сводите к наивным Europe/Moscow перед кэшем")
    elif tz_kinds == {"naive", "aware"}:
        q.add("timezone", "смешаны наивные и aware метки — несравнимы между собой")

    dup_mask = df.duplicated(subset=["ticker", "timestamp"], keep=False)
    n_dup = int(dup_mask.sum())
    if n_dup:
        q.add("duplicates", f"дубликаты (ticker,timestamp): {n_dup} строк не удалены",
              duplicates=n_dup)

    for ticker, g in df.groupby("ticker", sort=False):
        gt = pd.to_datetime(g["timestamp"])
        ordered = gt.is_monotonic_increasing
        if not ordered:
            q.add("order", f"{ticker}: метки идут не строго возрастающим порядком")
        gs = g.assign(_ts=gt).sort_values("_ts")

        step: pd.Timedelta | None
        if tf and str(tf).strip():
            step = parse_tf(tf)
        else:
            step = _infer_step(gs["_ts"])
        if step is not None and len(gs) > 1:
            gaps = gs["_ts"].diff().dropna()
            big = gaps[gaps > step * 1.5]
            if len(big):
                sample = ", ".join(str(gs["_ts"].iloc[i]) for i in big.index[:5])
                q.add("gaps", f"{ticker}: пропуски баров ({len(big)}); первые: {sample}",
                      gaps=len(big))

        zero_vol = g["volume"].fillna(0) == 0
        if int(zero_vol.sum()):
            q.add("zero_volume", f"{ticker}: нулевой объём на {int(zero_vol.sum())} барах",
                  zero_volume=int(zero_vol.sum()))

        # построчно по Series, иначе DataFrame-vs-Series alignment строит матрицу NxN
        ohlc = g[["open", "high", "low", "close"]]
        bad = (
            (ohlc <= 0).any(axis=1)
            | (g["high"] < g["low"])
            | (g["high"] < g[["open", "close"]].max(axis=1))
            | (g["low"] > g[["open", "close"]].min(axis=1))
        )
        if int(bad.sum()):
            q.add("bad_prices", f"{ticker}: неконсистентные цены на {int(bad.sum())} барах",
                  bad_prices=int(bad.sum()))

        n_nan = int(g[["open", "high", "low", "close"]].isna().sum().sum())
        if n_nan:
            q.add("missing_values", f"{ticker}: NaN в OHLC ({n_nan} значений)",
                  missing_values=n_nan)

    if len(q.problems) > _MAX_PROBLEMS:
        q.problems = q.problems[:_MAX_PROBLEMS]
        q.problems.append({"kind": "truncated",
                           "detail": "список проблем обрезан до 50 записей"})
    return q
