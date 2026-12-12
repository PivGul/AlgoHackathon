"""Реестр метрик отбора параметров (расширяется пользователями)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fw.registry import Registry

if TYPE_CHECKING:
    from fw.backtest import Metrics


def sharpe(m: Metrics) -> float:
    return m.sharpe


def total_return(m: Metrics) -> float:
    return m.total_return


def calmar(m: Metrics) -> float:
    if m.max_drawdown == 0:
        return float("nan")
    return m.total_return / abs(m.max_drawdown)


def n_trades(m: Metrics) -> float:
    return float(m.n_trades)


METRICS: Registry = Registry("Метрика отбора")
METRICS.register("sharpe")(sharpe)
METRICS.register("total_return")(total_return)
METRICS.register("calmar")(calmar)
METRICS.register("n_trades")(n_trades)
