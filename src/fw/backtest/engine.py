"""Движок бэктеста на vectorbt.

Инвариант 3: исполнение строго на СЛЕДУЮЩЕМ баре после сигнала. Стратегия
подаёт сигналы на закрытии бара t; движок сдвигает их на 1 бар и открывает
позиции по open/бару t+1 (vbt.from_signals по ценам сдвинутого ряда).

Инвариант 6: результат считается И при нулевых, И при заданных издержках.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import pandas as pd

import pandas as pd

logger = logging.getLogger(__name__)


@dataclass
class Costs:
    """Явные издержки. fees/slippage — доли, fixed_fees — абсолют за сделку."""

    fees: float = 0.0
    slippage: float = 0.0
    fixed_fees: float = 0.0

    @classmethod
    def from_cfg(cls, costs_cfg: Any) -> Costs:
        return cls(
            fees=float(costs_cfg.fees),
            slippage=float(costs_cfg.slippage),
            fixed_fees=float(costs_cfg.fixed_fees),
        )


@dataclass
class Metrics:
    sharpe: float = float("nan")
    total_return: float = float("nan")
    max_drawdown: float = float("nan")
    n_trades: int = 0
    win_rate: float = float("nan")
    final_equity: float = float("nan")


@dataclass
class BacktestResult:
    """Два прогона — при нулевых и при заданных издержках — всегда оба."""

    zero: Metrics
    with_costs: Metrics
    equity_zero: pd.Series[float] | None = None
    equity_with_costs: pd.Series[float] | None = None
    trades: pd.DataFrame | None = None  # журнал сделок
    shifted_shift_note: str = ""  # подтверждение next-bar для отчёта


def _portfolio_metrics(pf: Any, equity: pd.Series) -> Metrics:
    import numpy as np
    import pandas as pd

    trades = pf.trades.records_readable if hasattr(pf, "trades") else None
    n_trades = 0 if trades is None else len(trades)
    returns = equity.pct_change().dropna()
    if len(returns) == 0 or returns.std(ddof=1) in (0.0, np.nan):
        sharpe = float("nan")
    else:
        # годовое масштабирование из фактической частоты баров, не из предположений
        gaps = pd.to_datetime(equity.index).to_series().diff().dropna()
        bar = gaps.median() if len(gaps) else pd.Timedelta(minutes=1)
        bars_per_year = pd.Timedelta(days=365) / bar
        sharpe = float(returns.mean() / returns.std(ddof=1) * np.sqrt(bars_per_year))
    wins = 0.0
    if trades is not None and n_trades:
        pnl_col = [c for c in trades.columns if "Return" in str(c) or "PnL" in str(c)]
        if pnl_col:
            wins = float((trades[pnl_col[0]] > 0).mean())
    return Metrics(
        sharpe=sharpe,
        total_return=float(equity.iloc[-1] / equity.iloc[0] - 1),
        max_drawdown=float((equity / equity.cummax() - 1).min()),
        n_trades=n_trades,
        win_rate=wins,
        final_equity=float(equity.iloc[-1]),
    )


def run_backtest(
    data: Any,
    entries: pd.DataFrame,
    exits: pd.DataFrame,
    costs: Costs,
    init_cash: float = 100_000.0,
    direction: int = 0,
) -> BacktestResult:
    """vectorbt Portfolio.from_signals со сдвигом сигналов на 1 бар.

    direction: 0 — long/short, 1 — long-only, -1 — short-only.
    """
    import vectorbt as vbt

    close = data.wide("close")
    # next-bar: сигналы на t -> исполнение на t+1
    shifted_entries = entries.shift(1, fill_value=False).reindex(close.index).fillna(False)
    shifted_exits = exits.shift(1, fill_value=False).reindex(close.index).fillna(False)

    def run(fees: float, slippage: float, fixed: float):
        pf = vbt.Portfolio.from_signals(
            close,
            shifted_entries,
            shifted_exits,
            fees=fees,
            slippage=slippage,
            fixed_fees=fixed,
            init_cash=init_cash,
            direction=direction,
        )
        equity = pf.value()
        if isinstance(equity, pd.core.frame.DataFrame):
            equity = equity.sum(axis=1)
        return pf, equity

    pf0, eq0 = run(0.0, 0.0, 0.0)
    pfc, eqc = run(costs.fees, costs.slippage, costs.fixed_fees)

    trades = pfc.trades.records_readable
    return BacktestResult(
        zero=_portfolio_metrics(pf0, eq0),
        with_costs=_portfolio_metrics(pfc, eqc),
        equity_zero=eq0,
        equity_with_costs=eqc,
        trades=trades,
        shifted_shift_note="signals@t -> execution@t+1 (next-bar)",
    )
