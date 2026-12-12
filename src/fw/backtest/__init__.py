"""Бэктест: движок vectorbt (next-bar, два прогона издержек) + фьючерсная склейка."""

from __future__ import annotations

from fw.backtest.engine import BacktestResult, Costs, Metrics, run_backtest
from fw.backtest.futures import build_continuous, run_futures_backtest

__all__ = [
    "BacktestResult",
    "Costs",
    "Metrics",
    "build_continuous",
    "run_backtest",
    "run_futures_backtest",
]
