"""Фьючерсы: две серии цен и восстановление роллов по secid.

Инвариант 5 (ТЗ): две серии —
  * скорректированная по отношениям цен (для SИГНАЛОВ),
  * торгуемая (для денежного результата).
Роллы восстанавливаются по смене secid между барами. Для данных без
контрактной колонки secid режим отключается ЯВНО (use_contract_series=False).

Денежный результат считает собственный пунктовый симулятор (простой,
прозрачный): вход/выход на следующем баре, PnL = (путь × стоимость пункта).
Издержки — явные: комиссия за контракт, проскальзывание в пунктах.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

if TYPE_CHECKING:
    pass


@dataclass
class ContinuousSeries:
    adjusted: pd.Series  # для сигналов
    traded: pd.Series    # для денежного результата
    roll_points: pd.DatetimeIndex


def build_continuous(df: pd.DataFrame, ticker: str) -> ContinuousSeries:
    """Склейка контрактов одного тикера по смене secid (back-adjustment).

    На ролле из контракта A в B (бар i — первый бар B) фактор f = close[B,i]/close[A,i-1].
    Вся ПРОШЛАЯ часть ряда умножается на накопленный фактор:
    adjusted непрерывен, торгуемый содержит реальные перескоки цены.
    """
    g = df[df["ticker"] == ticker].sort_values("timestamp").copy()
    # FORTS торгует несколько контрактов одновременно; ликвидность ходит между
    # соседними контрактами бар к бару. Доминантный контракт берём НА ДЕНЬ
    # (суммарный объём за день) — смена доминанта между днями = ролл.
    if g["timestamp"].duplicated().any():
        day = g["timestamp"].dt.floor("D")
        day_vol = g.assign(_day=day).groupby(["_day", "secid"])["volume"].sum()
        dom = day_vol.groupby(level="_day").idxmax().map(lambda t: t[1])
        g = g.assign(_day=day).merge(dom.rename("_dom"), left_on="_day", how="left", right_index=True)
        g = g[g["secid"] == g["_dom"]].drop(columns=["_day", "_dom"])
    g = g.sort_values("timestamp").copy()
    if "secid" not in g.columns or g["secid"].isna().all():
        msg = (
            f"Фьючерсная склейка: в данных {ticker} нет колонки secid. "
            "Для данных без контрактов явно отключите режим: "
            "costs.futures.use_contract_series=False"
        )
        raise ValueError(msg)
    ts = pd.to_datetime(g["timestamp"])
    traded = pd.Series(g["close"].astype(float).values, index=ts)
    close = traded.to_numpy()
    sec = g["secid"].values
    roll_idx = [i for i in range(1, len(g)) if sec[i] != sec[i - 1]]
    adjusted = close.copy()
    # идём с конца: часть ряда ДО ролла k умножается на фактор ролла k
    # (накопление факторов из более поздних роллов уже в adjusted)
    for k in reversed(range(len(roll_idx))):
        i = roll_idx[k]
        f = close[i] / close[i - 1]
        adjusted[:i] *= f
    adjusted_s = pd.Series(adjusted, index=ts)
    return ContinuousSeries(
        adjusted=adjusted_s,
        traded=traded,
        roll_points=pd.DatetimeIndex([ts.iloc[i] for i in roll_idx]),
    )


def run_futures_backtest(
    series: ContinuousSeries,
    entries: pd.DataFrame,
    exits: pd.DataFrame,
    futures_cfg,
    init_cash: float = 1_000_000.0,
    direction: int = 1,
) -> dict:
    """Пунктовый симулятор с исполнением на следующем баре.

    entries/exits — boolean серия по одной колонке (тестируемый инструмент).
    Возвращает два набора метрик: zero / with_costs (как в основном движке).
    """
    e = entries.iloc[:, 0] if isinstance(entries, pd.DataFrame) else entries
    x = exits.iloc[:, 0] if isinstance(exits, pd.DataFrame) else exits
    idx = series.traded.index
    e = e.reindex(idx).shift(1, fill_value=False)  # next-bar
    x = x.reindex(idx).shift(1, fill_value=False)

    pv = float(futures_cfg.point_value)
    com = float(getattr(futures_cfg, "commission_per_contract", 0.0) or 0.0)
    slip = float(getattr(futures_cfg, "slippage_points", 0.0) or 0.0)

    results = {}
    for name, commission, slippage in (("zero", 0.0, 0.0), ("with_costs", com, slip)):
        cash = init_cash
        pos = 0
        entry_px = 0.0
        equity = pd.Series(index=idx, dtype=float)
        for i, _t in enumerate(idx):
            px = series.traded.iloc[i]
            if px != px:
                equity.iloc[i] = cash
                continue
            fill = px + (slippage if pos >= 0 else -slippage)
            if pos > 0:
                cash += (fill - entry_px) * pv
                entry_px = fill
            elif pos < 0:
                cash += (entry_px - fill) * pv
                entry_px = fill
            if pos == 0 and e.iloc[i] and i < len(idx) - 1:
                fill_in = px + (slippage if direction >= 0 else -slippage)
                pos = direction
                entry_px = fill_in
                cash -= commission
            elif pos != 0 and x.iloc[i]:
                pos = 0
                cash -= commission
            equity.iloc[i] = cash
        rets = equity.pct_change().dropna()
        sharpe = (
            float(rets.mean() / rets.std(ddof=1) * np.sqrt(252 * 8))
            if len(rets) > 2 and rets.std(ddof=1) > 0
            else float("nan")
        )
        results[name] = {
            "sharpe": sharpe,
            "total_return": float(equity.iloc[-1] / init_cash - 1),
            "max_drawdown": float((equity / equity.cummax() - 1).min()),
            "final_equity": float(equity.iloc[-1]),
        }
    return results
