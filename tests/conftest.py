"""Общие фикстуры: синтетические OHLCV, реальный ключ НЕ используется."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest


def make_ohlcv(
    n: int = 400,
    tickers: tuple[str, ...] = ("TST",),
    seed: int = 5,
    start: str = "2024-01-01 10:00",
    freq: str = "1h",
    drift: float = 0.0,
    spread_amp: float = 0.005,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    frames = []
    for t in tickers:
        steps = rng.normal(drift, 0.01, size=n)
        close = 100 * np.exp(np.cumsum(steps))
        open_ = np.concatenate([[100.0], close[:-1]])
        spread = np.abs(rng.normal(0, spread_amp, size=n)) * close
        frames.append(
            pd.DataFrame(
                {
                    "timestamp": pd.date_range(start, periods=n, freq=freq),
                    "ticker": t,
                    "open": open_,
                    "high": np.maximum(open_, close) + spread,
                    "low": np.minimum(open_, close) - spread,
                    "close": close,
                    "volume": rng.integers(100, 10000, size=n).astype(float),
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


@pytest.fixture
def ohlcv() -> pd.DataFrame:
    return make_ohlcv()


@pytest.fixture
def ohlcv_two() -> pd.DataFrame:
    return make_ohlcv(tickers=("AAA", "BBB"), seed=9)


@pytest.fixture
def multidata(ohlcv):
    from fw.strategies.multidata import MultiData

    return MultiData(ohlcv)
