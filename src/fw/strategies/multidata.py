"""MultiData: wide-представление мульти-инструментных данных и выравнивание
старшего таймфрейма без утечки будущего."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

COLUMNS = ("open", "high", "low", "close", "volume")


class MultiData:
    """Обёртка над стандартным фреймом (timestamp, ticker, open...).

    wide(col) -> DataFrame (index=timestamp, columns=tickers).
    """

    def __init__(self, df: pd.DataFrame) -> None:
        required = ("timestamp", "ticker", *COLUMNS)
        missing = [c for c in required if c not in df.columns]
        if missing:
            msg = f"MultiData: в данных отсутствуют колонки {missing}"
            raise ValueError(msg)
        self.df = df.sort_values(["ticker", "timestamp"]).reset_index(drop=True)
        self._caches: dict[str, pd.DataFrame] = {}
        self._higher: dict[tuple[str, int], pd.DataFrame] = {}

    @property
    def tickers(self) -> list[str]:
        return sorted(self.df["ticker"].unique().tolist())

    def wide(self, col: str = "close") -> pd.DataFrame:
        if col not in self._caches:
            self._caches[col] = self.df.pivot_table(
                index="timestamp", columns="ticker", values=col, aggfunc="last"
            ).sort_index()
        return self._caches[col]

    def with_higher_tf(self, higher_df: pd.DataFrame, higher_tf: str) -> pd.DataFrame:
        """Выровнять данные старшего таймфрейма на индекс базовых баров.

        Значение старшего бара становится доступно только ПОСЛЕ закрытия его
        периода: берём bar_end+1 метку и делаем forward-fill на базовом индексе.
        Фича на баре t видит только завершённые старшие бары.
        """
        import pandas as pd

        key = (higher_tf, id(higher_df))
        if key in self._higher:
            return self._higher[key]
        idx = self.wide("close").index
        h = higher_df.copy()
        h["timestamp"] = pd.to_datetime(h["timestamp"])
        if "bar_end" in h.columns:
            h["available"] = pd.to_datetime(h["bar_end"]) + pd.Timedelta(seconds=1)
        else:
            h["available"] = h["timestamp"]
        piv = h.pivot_table(index="available", columns="ticker", values="close", aggfunc="last")
        merged = piv.reindex(idx.union(piv.index)).ffill().reindex(idx)
        self._higher[key] = merged
        return merged

    def slice_by_index(self, timestamps: pd.DatetimeIndex) -> MultiData:
        """Взрезать строки по индексу меток (для IS/OOS разбиения)."""
        ts = self.wide("close").index
        keep = ts.isin(timestamps)
        df = self.df[self.df["timestamp"].isin(ts[keep])].copy()
        return MultiData(df)

    def __repr__(self) -> str:
        return f"MultiData(rows={len(self.df)}, tickers={self.tickers})"


def from_wide(wide: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Собрать стандартный фрейм из словаря 'колонка -> wide DataFrame' (long-формат)."""
    import pandas as pd

    cols = {name: w.stack(dropna=True) for name, w in wide.items()}
    out = pd.DataFrame(cols).reset_index()
    out.columns = ["timestamp", "ticker", *out.columns[2:]]
    return out
