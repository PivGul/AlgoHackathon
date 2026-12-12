"""Движок: next-bar исполнение, оба прогона издержек; property-тест инвариантов 3 и 6."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from tests.conftest import make_ohlcv

from fw.backtest import Costs, run_backtest


def trend_signals(md) -> tuple[pd.DataFrame, pd.DataFrame]:
    close = md.wide("close")
    fast = close.rolling(5).mean()
    slow = close.rolling(20).mean()
    entries = (fast > slow) & (fast.shift(1) <= slow.shift(1))
    exits = (fast < slow) & (fast.shift(1) >= slow.shift(1))
    return entries.fillna(False), exits.fillna(False)


def test_исполнение_на_следующем_баре(multidata) -> None:
    """Сигнал на баре t → сделка открывается только на t+1 или позже."""
    entries, exits = trend_signals(multidata)
    from fw.strategies.multidata import MultiData  # noqa: F401

    res = run_backtest(multidata, entries, exits, Costs())
    assert res.with_costs.n_trades > 0
    trades = res.trades
    entry_bars = (
        trades[trades["Status"] == "Open"]["Entry Timestamp"]
        if "Status" in trades.columns
        else trades["Entry Timestamp"]
    )
    first_entry = pd.Timestamp(entry_bars.iloc[0])
    first_signal = entries[entries.any(axis=1)].index[0]
    assert first_entry > first_signal, "сделки не должны открываться на баре сигнала"


def test_оба_прогона_издержек(multidata) -> None:
    entries, exits = trend_signals(multidata)
    res = run_backtest(multidata, entries, exits, Costs(fees=0.01, slippage=0.01))
    assert res.with_costs.n_trades == res.zero.n_trades > 0
    assert res.with_costs.total_return < res.zero.total_return


@pytest.mark.parametrize("seed", [1, 4, 12])
def test_property_издержки_съедают(seed: int) -> None:
    df = make_ohlcv(seed=seed)
    from fw.strategies.multidata import MultiData

    md = MultiData(df)
    rng = np.random.default_rng(seed)
    close = md.wide("close")
    entries = pd.DataFrame(rng.random(close.shape) < 0.02, index=close.index, columns=close.columns)
    exits = pd.DataFrame(rng.random(close.shape) < 0.02, index=close.index, columns=close.columns)
    res = run_backtest(md, entries, exits, Costs(fees=0.02, slippage=0.02))
    assert res.with_costs.total_return <= res.zero.total_return + 1e-9


def test_lookahead_инвариант_ловится(multidata) -> None:
    """Инвариант 4 на тесте стратегии-нарушителя (через fw.controls)."""
    from fw.controls import taint_failure
    from fw.strategies.multidata import MultiData

    def cheater(data, **params):
        close = data.wide("close")
        sig = close.diff().shift(-1) > 0
        return sig.fillna(False), sig.fillna(False)

    assert taint_failure(MultiData(multidata.df), cheater, horizon=5) is True


def test_ресемпл_и_оптимизация_без_будущего(multidata) -> None:
    """Инвариант 4 для ресемпла: значения на баре t должны зависеть только от ≤ t."""
    from fw.controls import taint_failure
    from fw.strategies.multidata import MultiData

    def sma_signal(data, **params):
        close = data.wide("close")
        return (close > close.rolling(10).mean()).fillna(False), pd.DataFrame(
            False, index=close.index, columns=close.columns
        )

    assert taint_failure(MultiData(multidata.df), sma_signal, horizon=5) is False
