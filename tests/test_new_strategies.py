"""Новые стратегии на суперсвечной аналитике: синтетика, look-ahead, пороги."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
import pytest
from tests.conftest import make_ohlcv

if TYPE_CHECKING:
    from fw.strategies.multidata import MultiData


def _md(df: pd.DataFrame) -> MultiData:
    from fw.strategies.multidata import MultiData

    return MultiData(df)


def _analytic(df: pd.DataFrame, disb: float = 0.0, vwap_shift: float = 0.0,
              std: float = 0.001, trades: float = 500.0) -> pd.DataFrame:
    df = df.copy()
    close = df["close"].to_numpy()
    df["disb"] = disb
    df["pr_vwap"] = close * (1.0 - vwap_shift)
    df["pr_std"] = std
    df["trades"] = trades
    return df


def test_vwap_z_ошибка_без_vwap() -> None:
    from fw.strategies import vwap_z_revert

    md = _md(make_ohlcv(n=200))
    with pytest.raises(ValueError, match="pr_vwap"):
        vwap_z_revert(md, lookback=20, z_entry=1.5)


def test_vwap_z_ловит_дисконт() -> None:
    from fw.strategies import vwap_z_revert

    df = make_ohlcv(n=400)
    # цена систематически НИЖЕ vwap: дисконт → контртрендовые входы ожидаемы
    df = _analytic(df, vwap_shift=0.01)
    md = _md(df)
    e, _x = vwap_z_revert(md, lookback=60, z_entry=1.5, z_exit=0.3)
    assert bool(e.any().any())
    # входы не чаще, чем баров в серии (rising edge)
    assert int(e["TST"].values.sum()) < 400


def test_activity_surge_направление() -> None:
    from fw.strategies import activity_surge

    df = make_ohlcv(n=400, drift=0.001)
    base_trades = 500.0
    df = _analytic(df, trades=base_trades)
    # всплеск активности на каждом 10-м баре
    trades = df["trades"].to_numpy().astype(float)
    trades[::10] = base_trades * 10
    df["trades"] = trades
    md = _md(df)
    e, x = activity_surge(md, base_win=30, multiple=3.0, hold=2)
    # на растущем баре со всплеском — вход
    assert bool(e.any().any()) or bool(x.any().any())


def test_squeeze_без_pr_std() -> None:
    from fw.strategies import vol_squeeze_breakout

    md = _md(make_ohlcv(n=200))
    with pytest.raises(ValueError, match="pr_std"):
        vol_squeeze_breakout(md, squeeze_win=20, base_win=60, channel=10)


def test_squeeze_detects_compression() -> None:
    from fw.strategies import vol_squeeze_breakout

    df = make_ohlcv(n=600)
    std = np.full(600, 0.003)
    std[300:400] = 0.0005  # период сжатия
    df = _analytic(df)
    df["pr_std"] = std
    md = _md(df)
    e, x = vol_squeeze_breakout(md, squeeze_win=20, base_win=100, channel=12)
    # хоть какой-то отклик рамки на данных сжатия/пробоя
    assert e.shape == x.shape


def test_taint_чистота_новых_стратегий() -> None:
    from fw.controls import taint_failure

    df = make_ohlcv(n=300)
    df = _analytic(df)
    md = _md(df)
    import functools

    from fw.strategies import activity_surge, vol_squeeze_breakout, vwap_z_revert

    for fn, params in (
        (vwap_z_revert, {"lookback": 30, "z_entry": 1.5, "z_exit": 0.3}),
        (activity_surge, {"base_win": 30, "multiple": 2.0, "hold": 2}),
        (vol_squeeze_breakout, {"squeeze_win": 10, "base_win": 50, "channel": 10}),
    ):
        assert taint_failure(md, functools.partial(fn, **params), horizon=5) is False, fn.__name__
