"""Стратегия flow_imbalance: синтетические данные + инварианты."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
import pytest
from tests.conftest import make_ohlcv

if TYPE_CHECKING:
    from fw.strategies.multidata import MultiData


def _multidata_with_disb(df: pd.DataFrame) -> MultiData:
    from fw.strategies.multidata import MultiData

    df = df.copy()
    rng = np.random.default_rng(4)
    df["disb"] = rng.uniform(-1, 1, size=len(df))
    return MultiData(df)


def test_flow_missing_disb_понятная_ошибка() -> None:
    from fw.strategies import flow_imbalance
    from fw.strategies.multidata import MultiData

    md = MultiData(make_ohlcv(n=100))
    with pytest.raises(ValueError, match="disb"):
        flow_imbalance(md, lookback=3)
    del md


def test_flow_сигналы_и_холдинг() -> None:
    from fw.strategies import flow_imbalance
    from fw.strategies.multidata import MultiData

    df = make_ohlcv(n=300)
    df["disb"] = 1.0  # постоянно сильный buy-дисбаланс
    md = MultiData(df)
    entries, exits = flow_imbalance(md, lookback=3, threshold=0.5, hold=2)
    assert bool(entries.any().any())
    first_idx = int(np.flatnonzero(entries["TST"].values)[0])
    # lookback требует lookback баров истории: вход на баре lookback-1
    assert first_idx == 2
    # выход ровно через hold баров после входа, нигде раньше
    assert not exits["TST"].iloc[: first_idx + 2].any()  # hold=2
    assert exits["TST"].iloc[first_idx + 2]
    # повторных входов нет: disb постоянен, raw всё время True — сигнал один раз
    assert int(entries["TST"].values.sum()) == 1


def test_flow_порог_отсекает() -> None:
    from fw.strategies import flow_imbalance
    from fw.strategies.multidata import MultiData

    df = make_ohlcv(n=300)
    df["disb"] = 0.05  # слабый дисбаланс — ниже порога
    md = MultiData(df)
    entries, _ = flow_imbalance(md, lookback=3, threshold=0.5, hold=1)
    assert not entries.any().any()


def test_flow_revert_контртренд() -> None:
    from fw.strategies import flow_imbalance
    from fw.strategies.multidata import MultiData

    df = make_ohlcv(n=300)
    df["disb"] = -1.0  # устойчивый sell-дисбаланс
    md = MultiData(df)
    e, _x = flow_imbalance(md, lookback=3, threshold=0.5, hold=2, side="revert")
    assert bool(e.any().any())  # переторгованность продавцами → лонг
    first = int(np.flatnonzero(e["TST"].values)[0])
    assert first == 2
    assert int(e["TST"].values.sum()) == 1
    # pressure на тех же данных сигналов не даёт
    e2, _ = flow_imbalance(md, lookback=3, threshold=0.5, hold=2, side="pressure")
    assert not e2.any().any()
