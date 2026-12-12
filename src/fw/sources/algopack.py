"""Источник MOEX AlgoPack: moexalgo 2.3.2 + прямой REST как fallback.

Форматы запросов, авторизация и лимиты — из официальной документации
(контекст в algopack-llms, навыки в algopack-skills):
  - свечи: Ticker.candles(start, end, period), нативные таймфреймы
    1min/10min/1h/1D/1W/1M (OpenAPI: interval 1/10/60/24/7/31, плюс 4=квартал);
  - суперсвечи: Market.tradestats/orderstats/obstats(date, offset);
  - пагинация: параметр offset; по датам — цикл per-day;
  - без date/from/till библиотека бросает исключение, поэтому период здесь обязателен.

Никаких значений tickers/таймфреймов/периодов по умолчанию: fetch получает
ровно то, что задал пользователь.
"""

from __future__ import annotations

import datetime as dt
import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

    from fw.sources.base import FetchResult

import pandas as pd

from fw.errors import MissingKeyError

# нативные таймфреймы AlgoPack -> код interval (llms-openapi.yaml, /candles.json)
INTERVAL_BY_TF: dict[str, int] = {
    "1min": 1,
    "10min": 10,
    "1h": 60,
    "1D": 24,
    "1W": 7,
    "1M": 31,
    "4Q": 4,
}
ANALYTICS_DS = ("tradestats", "orderstats", "obstats")


def api_key() -> str:
    """Ключ из окружения; нет ключа — понятная ошибка, а не трейсбек."""
    key = os.environ.get("MOEX_ALGOPACK_KEY", "")
    if not key:
        raise MissingKeyError.algopack()
    return key


def init_session(key: str) -> None:
    """Подключить токен: moexalgo переключит base URL на apim.moex.com."""
    from moexalgo import session

    session.TOKEN = key
    session.default = session.Client(verify=False)


_CANDLE_COLS = ("open", "close", "high", "low", "volume")


def _candles_standard(df: pd.DataFrame, ticker: str) -> pd.DataFrame:
    from fw.sources.base import standardize

    out = df.copy()
    out["Ticker"] = ticker  # moexalgo возвращает свечи без тикера — проставляем явно
    return standardize(
        out,
        column_map=[
            ("Ticker", "ticker"),
            ("open", "open"),
            ("close", "close"),
            ("high", "high"),
            ("low", "low"),
            ("value", "value"),
            ("volume", "volume"),
            ("begin", "timestamp"),
            ("end", "bar_end"),
        ],
        extra=["value", "bar_end"],
    )


def _fetch_candles_lib(ticker: str, tf: str, start: str, end: str | None) -> pd.DataFrame:
    from moexalgo import Ticker

    if tf not in INTERVAL_BY_TF:
        msg = (
            f"Таймфрейм '{tf}' не нативный для AlgoPack. Нативные: {sorted(INTERVAL_BY_TF)}. "
            "Для прочих (5min, 15min, 2W, ...) загрузите 1min/10min и ресемплите через fw.data.resample."
        )
        raise ValueError(msg)
    return Ticker(ticker).candles(start=start, end=end, period=tf)


_CANDLE_COLS = ("open", "close", "high", "low", "volume")


class AlgoPackDS:
    """Источник AlgoPack. datasets: candles (базовый), tradestats/orderstats/obstats."""

    name = "algopack"

    def fetch(
        self,
        tickers: list[str],
        tf: str,
        start: str,
        end: str | None = None,
        datasets: list[str] | None = None,
    ) -> FetchResult:
        from fw.sources.algopack_fetch import fetch_candles_range, market_dataset_range
        from fw.sources.base import FetchResult, validate_standard

        key = api_key()
        init_session(key)
        want = datasets or ["candles"]
        unknown = [d for d in want if d != "candles" and d not in ANALYTICS_DS]
        if unknown:
            msg = f"Неизвестные наборы AlgoPack: {unknown}. Аналитика: {list(ANALYTICS_DS)}"
            raise ValueError(msg)

        frames = fetch_candles_range(tickers, tf, start, end)
        data = (
            pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=_CANDLE_COLS)
        )
        validate_standard(data)

        extra: dict[str, pd.DataFrame] = {}
        for ds in [d for d in want if d in ANALYTICS_DS]:
            extra[ds] = market_dataset_range(ds, start, end or start, tickers)
        return FetchResult(data=data, extra=extra)


def rest_candles(
    token: str, ticker: str, tf: str, start: str, end: str | None
) -> pd.DataFrame:
    """Прямой REST к apim.moex.com/iss (fallback, если moexalgo недоступен)."""
    import httpx

    from fw.sources.base import standardize

    interval = INTERVAL_BY_TF[tf]
    url = "https://apim.moex.com/iss/engines/stock/markets/shares/boards/TQBR/"
    url += f"securities/{ticker}/candles.json"
    start_pos = 0
    params: dict[str, int | str] = {"from": start, "interval": interval, "start": start_pos}
    if end:
        params["till"] = str(end)
    frames = []
    for _ in range(10_000):  # защита от бесконечного цикла; лимит строк от сервера
        with httpx.Client(timeout=60) as client:
            resp = client.get(url, params=params, headers={"Authorization": f"Bearer {token}"})
        resp.raise_for_status()
        candles = resp.json()["candles"]
        if not candles["data"]:
            break
        frames.append(pd.DataFrame(candles["data"], columns=candles["columns"]))
        start_pos += len(candles["data"])
        params["start"] = start_pos
    raw = pd.concat(frames, ignore_index=True)
    out = standardize(
        raw,
        column_map=[("begin", "timestamp"), ("end", "bar_end")],
        extra=["value", "bar_end"],
    )
    out["ticker"] = ticker
    return out


def daterange(start: str, end: str) -> list[dt.date]:
    """Список дат включительно (суперсвечи запрашиваются per-day, offset не поддерживает диапазон)."""
    d0 = dt.date.fromisoformat(start)
    d1 = dt.date.fromisoformat(end)
    out = []
    d = d0
    while d <= d1:
        out.append(d)
        d += dt.timedelta(days=1)
    return out
