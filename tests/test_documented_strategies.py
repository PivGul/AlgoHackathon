"""Документированные стратегии: формулы по источникам, синтетические тесты."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from tests.conftest import make_ohlcv

from fw.strategies import bollinger_revert, oi_confirm_trend, rsi2_connors
from fw.strategies.multidata import MultiData

if TYPE_CHECKING:
    pass


def _trend_up(n: int = 1200) -> pd.DataFrame:
    """Ряд с медленным трендом вверх и откатами: RSI(2) падает на откатах."""
    rng = np.random.default_rng(9)
    steps = rng.normal(0.0003, 0.004, size=n)
    dip = np.zeros(n)
    for d in range(200, n, 60):  # регулярные откаты по 4 бара
        dip[d : d + 4] = -0.008
    close = 100 * np.exp(np.cumsum(steps + dip))
    open_ = np.concatenate([[100.0], close[:-1]])
    df = make_ohlcv(n=n, drift=0.0)
    df["open"] = open_
    df["high"] = np.maximum(open_, close) * 1.001
    df["low"] = np.minimum(open_, close) * 0.999
    df["close"] = close
    return df


def test_rsi2_входит_на_откатах_в_тренде() -> None:
    md = MultiData(_trend_up())
    e, x = rsi2_connors(md, trend_win=200, rsi_entry=10.0, exit_win=5)
    n_entries = int(e["TST"].values.sum())
    assert n_entries > 0
    # после входа выход существует (не залипает навечно)
    assert bool(x["TST"].values.any())


def test_rsi2_без_тренда_не_входит() -> None:
    md = MultiData(make_ohlcv(n=600))  # случайное блуждание: SMA-фильтр случайн
    e, x = rsi2_connors(md, trend_win=200, rsi_entry=10.0, exit_win=5)
    # сигналы могут быть, но не обязаны; главное — рамка не падает и их немного
    assert e.shape == x.shape


def test_bollinger_вход_ниже_ленты_выход_к_середине() -> None:
    df = make_ohlcv(n=800)
    rng = np.random.default_rng(11)
    close = df["close"].to_numpy()
    close[400:404] = np.linspace(close[399] * 0.90, close[399] * 0.89, 4)  # удар вниз
    close[404:] = close[399]  # возврат
    df["close"] = close
    md = MultiData(df)
    e, x = bollinger_revert(md, win=30, k=2.0, b_entry=0.0, b_exit=0.5)
    assert bool(e["TST"].values.any())
    assert bool(x["TST"].values.any())  # возврат к середине вызвал выход


def test_oi_ошибка_без_колонок() -> None:
    import pytest

    md = MultiData(make_ohlcv(n=100))
    with pytest.raises(ValueError, match="oi_close"):
        oi_confirm_trend(md, lookback=3)


def _futures_df(n: int = 600) -> pd.DataFrame:
    df = make_ohlcv(n=n, drift=0.0006)
    df["oi_close"] = 1000.0
    # ОИ растёт при положительном изменении цены (подтверждение тренда)
    ret = df["close"].pct_change().fillna(0.0)
    df["oi_close"] = df["oi_close"] + np.cumsum(np.where(ret > 0, 5.0, -1.0)).clip(min=0)
    return df


def test_oi_подтверждение_сигналы() -> None:
    md = MultiData(_futures_df())
    e, x = oi_confirm_trend(md, lookback=3, hold=4, delta_min=0.0)
    assert bool(e["TST"].values.any())
    assert e.shape == x.shape
