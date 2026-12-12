"""Помощники выгрузки AlgoPack: диапазоны свечей и суперсвечей.

Свечи: у Ticker.candles нет явной пагинации в диапазоне — загрузка целиком
диапазона одним вызовом (сервер отдаёт полную историю диапазона).

Суперсвечи: официальная механика — per-day `Market.<dataset>(date=...)`,
метод отдаёт все инструменты доски за день; тикеры фильтруем локально.
Это соответствует market call limit и не завязывается на raw start.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd


def fetch_candles_range(
    tickers: list[str], tf: str, start: str, end: str | None
) -> list[pd.DataFrame]:
    from moexalgo import Ticker

    from fw.sources.algopack import _candles_standard

    frames = []
    for ticker in tickers:
        raw = Ticker(ticker).candles(start=start, end=end, period=tf)
        frames.append(_candles_standard(raw, ticker))
    return frames


def market_dataset_range(ds: str, start: str, end: str, tickers: list[str]) -> pd.DataFrame:
    from moexalgo import Market

    from fw.sources.algopack import daterange

    eq = Market("EQ")
    fn = getattr(eq, ds)
    frames = []
    for d in daterange(start, end or start):
        df = fn(date=d.isoformat())
        if df is not None and len(df):
            rows = df[df["Ticker"].isin(tickers)] if "Ticker" in df.columns else df
            if len(rows):
                frames.append(rows)
    if not frames:
        msg = (
            f"AlgoPack {ds}: за {start}..{end or start} для {tickers} данных нет. "
            "Причины: недоступность набора по вашему тарифу, нет торгов в периоде, "
            "или дата ещё не закрыта биржей."
        )
        raise RuntimeError(msg)
    return pd.concat(frames, ignore_index=True)
