"""Источники, качество, ресемпл, кэш."""

from __future__ import annotations

import pytest
from tests.conftest import make_ohlcv

from fw.data.quality import check_quality
from fw.data.resample import resample_ohlcv

# --- FilesDS / DataFrameDS --------------------------------------------------

def test_files_fetch_алиасы(tmp_path) -> None:
    df = make_ohlcv(n=50)
    df = df.rename(columns={"timestamp": "time", "ticker": "asset"})
    p = tmp_path / "data.csv"
    df.to_csv(p, index=False)
    from fw.sources.files import FilesDS

    out = FilesDS().fetch(tickers=["TST"], tf="1min", start="", path=str(p))
    assert set(("timestamp", "ticker", "open", "high", "low", "close", "volume")).issubset(out.data)


def test_files_missing_tickers(tmp_path) -> None:
    df = make_ohlcv(n=50)
    p = tmp_path / "d.csv"
    df.to_csv(p, index=False)
    from fw.sources.files import FilesDS

    with pytest.raises(ValueError, match="нет ни одного"):
        FilesDS().fetch(tickers=["NOPE"], tf="1min", start="", path=str(p))


def test_dataframe_fetch_filter() -> None:
    from tests.conftest import make_ohlcv as mk

    from fw.sources.dataframe import DataFrameDS

    both = mk(tickers=("A", "B"), seed=3, n=48, start="2024-01-01 00:00")
    ds = DataFrameDS(both)
    out = ds.fetch(tickers=["A"], tf="1h", start="2024-01-02")
    assert set(out.data["ticker"]) == {"A"}
    assert out.data["timestamp"].min() >= __import__("pandas").Timestamp("2024-01-02")


# --- качество ---------------------------------------------------------------

def test_дубликаты_логируются() -> None:
    df = make_ohlcv(n=100)
    dup = df.iloc[[5]]
    broken = _concat(df, dup)
    q = check_quality(broken, "1h")
    assert any(p["kind"] == "duplicates" for p in q.problems)


def test_порядок_логируется() -> None:
    df = make_ohlcv(n=100)
    broken = _concat(df.iloc[10:], df.iloc[:10])
    q = check_quality(broken, "1h")
    assert any(p["kind"] == "order" for p in q.problems)


def test_чинки_нет_данные_не_правятся() -> None:
    df = make_ohlcv(n=100)
    broken = _concat(df.iloc[10:], df.iloc[:10])
    q = check_quality(broken, "1h")
    assert len(q.problems) > 0
    assert q.to_report()["n_problems"] > 0


def _concat(*parts, **kw_for):
    import pandas as pd

    return pd.concat(parts, ignore_index=True)


# --- ресемпл ----------------------------------------------------------------

def test_resample_агрегация() -> None:
    df = make_ohlcv(n=48, freq="1h", start="2024-01-01 00:00")
    out = resample_ohlcv(df, "4h")
    assert len(out) == 12
    first = out.iloc[0]
    assert first["high"] == df[:4]["high"].max()
    assert first["volume"] == df[:4]["volume"].sum()


def test_resample_тф_ошибка() -> None:
    df = make_ohlcv(n=10)
    with pytest.raises(ValueError, match="разобрать"):
        resample_ohlcv(df, "7x")


def test_resample_сохраняет_суперсвечные_колонки() -> None:
    df = make_ohlcv(n=48, freq="1h", start="2024-01-01 00:00")
    df["val_b"] = 1.0
    df["val_s"] = 2.0
    df["disb"] = 0.3
    out = resample_ohlcv(df, "4h")
    assert "val_b" in out.columns and "disb" in out.columns
    assert out["val_b"].iloc[0] == 4.0
    assert out["disb"].iloc[0] == 0.3
