"""Реестр фич.

Фича — функция (data: MultiData, params) -> pandas-объект, выровненный
по барам данных. Инвариант: фича на баре t использует только данные ≤ t
(проверяется контрольным испытанием-тейнтом и property-тестами).

Встроенные фичи построены на pandas/vectorbt (ta-lib опционально, если
установлен: реестр примет любую функцию).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from fw.registry import Registry


def _wide(data, col: str = "close") -> pd.DataFrame:
    return data.wide(col)


# --- встроенные фичи -------------------------------------------------------

def f_sma(data, params: dict) -> pd.DataFrame:
    window = int(params["window"])
    return _wide(data, "close").rolling(window, min_periods=params.get("min_periods", window)).mean()


def f_ema(data, params: dict) -> pd.DataFrame:
    window = int(params["window"])
    return _wide(data, "close").ewm(span=window, adjust=not params.get("adjust", False)).mean()


def f_rsi(data, params: dict) -> pd.DataFrame:
    window = int(params["window"])
    close = _wide(data, "close")
    delta = close.diff()
    up = delta.clip(lower=0.0)
    down = -delta.clip(upper=0.0)
    roll_up = up.ewm(alpha=1 / window, adjust=False).mean()
    roll_down = down.ewm(alpha=1 / window, adjust=False).mean()
    rs = roll_up / roll_down.replace(0.0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50.0)


def f_atr(data, params: dict) -> pd.DataFrame:
    window = int(params["window"])
    high, low, close = _wide(data, "high"), _wide(data, "low"), _wide(data, "close")
    prev_close = close.shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    ).max(axis=1)
    return tr.rolling(window, min_periods=window).mean()


def f_volatility(data, params: dict) -> pd.DataFrame:
    window = int(params["window"])
    close = _wide(data, "close")
    ret = close.pct_change()
    return ret.rolling(window, min_periods=window).std()


FEATURES: Registry = Registry("Фича")

FEATURES.register("sma")(f_sma)
FEATURES.register("ema")(f_ema)
FEATURES.register("rsi")(f_rsi)
FEATURES.register("atr")(f_atr)
FEATURES.register("volatility")(f_volatility)
