"""Фьючерсы: склейка по secid, две серии, пунктовый симулятор."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from fw.backtest.futures import build_continuous, run_futures_backtest


def fut_frame() -> pd.DataFrame:
    n = 20
    ts = pd.date_range("2024-01-01 10:00", periods=n, freq="1h")
    prices = np.linspace(100, 110, n)
    # контракты меняются на 10-м баре с перескоком цены
    secid = ["H"] * 10 + ["K10"] * 10
    close = prices.copy()
    close[10:] += 2.0  # перескок экспириции
    return pd.DataFrame(
        {
            "timestamp": ts,
            "ticker": "FT",
            "secid": secid,
            "open": close - 0.5,
            "high": close + 1,
            "low": close - 1,
            "close": close,
            "volume": np.linspace(10, 20, n),
        }
    )


def test_склейка_две_серии() -> None:
    s = build_continuous(fut_frame(), "FT")
    # торгуемая содержит перескок на ролле
    assert s.traded.diff().iloc[10] > 1.0
    # скорректированная непрерывна на ролле (шаг ~ линейному тренду, без перескока)
    adj_step = s.adjusted.diff()
    assert abs(adj_step.iloc[10]) <= np.abs(adj_step.dropna()).median() * 2 + 1e-9
    # и коррекция затрагивает только прошлое: хвост совпадает с торгуемой
    pd.testing.assert_series_equal(s.adjusted.iloc[10:], s.traded.iloc[10:], check_names=False)


def test_без_secid_ошибка() -> None:
    df = fut_frame().drop(columns=["secid"])
    with pytest.raises(ValueError, match="use_contract_series"):
        build_continuous(df, "FT")


def test_следующий_бар_и_издержки() -> None:
    s = build_continuous(fut_frame(), "FT")

    class FC:
        point_value = 10.0
        commission_per_contract = 1.0
        slippage_points = 0.5

    idx = s.traded.index
    entries = pd.DataFrame(False, index=idx, columns=["FT"])
    entries.iloc[[2]] = True
    exits = pd.DataFrame(False, index=idx, columns=["FT"])
    exits.iloc[[12]] = True

    out = run_futures_backtest(s, entries, exits, FC())
    zero = out["zero"]
    costs = out["with_costs"]
    assert costs["final_equity"] < zero["final_equity"]
    assert zero["total_return"] > 0  # лонг на растущем ряде зарабатывает
