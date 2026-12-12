"""Источник ahdata.ru: каркас без сети и без реального ключа."""

from __future__ import annotations

import csv
import gzip
import zipfile
from pathlib import Path

import pytest


def test_согласие_на_отправку_ключа() -> None:
    """Без allow_send_key фактических запросов нет — ключ не уходит на сторонний сайт."""
    import os

    from fw.sources.ahdata import AhDataClient, AhDataError

    os.environ.setdefault("MOEX_ALGOPACK_KEY", "not-a-real-key-for-unit-test-only")
    c = AhDataClient()
    with pytest.raises(AhDataError, match="явного согласия"):
        c.authenticate()
    assert not c.authenticated


def test_неизвестный_датасет() -> None:
    from fw.sources.ahdata import AhDataClient, AhDataError

    c = AhDataClient()
    with pytest.raises(AhDataError, match="Формат"):
        c.dataset_months("nonsense")
    with pytest.raises(AhDataError, match="таймфрейм"):
        c.list_files("stocks.tradestats.5min_x")


def test_имена_датасетов() -> None:
    from fw.sources.ahdata import AhDataError, ahdata_dataset_name

    assert ahdata_dataset_name("tradestats", "stocks", "5min") == "stocks.tradestats.5min"
    assert ahdata_dataset_name("candles", "stocks", "1d") == "stocks.candles.1d"
    with pytest.raises(AhDataError):
        ahdata_dataset_name("tradestats", "stocks", "1min")  # только 5min/1d


def test_список_доступных_сочетаний() -> None:
    from fw.sources.ahdata import DATASET_ASSETS

    assert "1h" in DATASET_ASSETS["candles"]["stocks"]
    assert DATASET_ASSETS["tradestats"]["futures"] == {"5min", "1d"}


def _csv_bytes(columns: list[str], rows: list[list]) -> bytes:
    import io

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(columns)
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


_STD = ["timestamp", "ticker", "open", "high", "low", "close", "volume"]


def test_read_archive_csv(tmp_path: Path) -> None:
    from fw.sources.ahdata_files import read_archive

    p = tmp_path / "a.csv"
    p.write_bytes(_csv_bytes(_STD, [["2024-01-01 10:00", "SBER", 1, 2, 0.5, 1.5, 100]]))
    df = read_archive(p)
    assert list(df.columns) == _STD


def test_read_archive_gzip(tmp_path: Path) -> None:
    from fw.sources.ahdata_files import read_archive

    p = tmp_path / "a.csv.gz"
    p.write_bytes(gzip.compress(_csv_bytes(_STD, [["2024-01-01 10:00", "SBER", 1, 2, 0.5, 1.5, 100]])))
    df = read_archive(p)
    assert "timestamp" in df.columns


def test_read_archive_zip(tmp_path: Path) -> None:
    from fw.sources.ahdata_files import read_archive

    p = tmp_path / "a.zip"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("inner.csv", _csv_bytes(_STD, [["2024-01-01 10:00", "SBER", 1, 2, 0.5, 1.5, 100]]))
    df = read_archive(p)
    assert "close" in df.columns


def test_ahdata_ds_не_суперсвечи_понятная_ошибка(tmp_path: Path) -> None:
    from fw.sources.ahdata_ds import AhDataDS

    plain = ["datetime", "secid", "open", "high", "low", "close", "volume"]
    p = tmp_path / "a.csv"
    p.write_bytes(_csv_bytes(plain, [["2024-01-01 10:00", "SBER", 1, 2, 0.5, 1.5, 100]]))
    with pytest.raises(ValueError, match="не суперсвечи"):
        AhDataDS().fetch(tickers=["SBER"], tf="1h", start="", path=str(p))


def test_ahdata_ds_суперсвечи_фьючерсы(tmp_path: Path) -> None:
    from fw.sources.ahdata_ds import AhDataDS

    cols = ["tradedate", "tradetime", "ticker", "asset_code", "pr_open", "pr_high", "pr_low",
            "pr_close", "vol", "val", "trades", "pr_vwap", "disb", "pr_std"]
    p = tmp_path / "f.zip"
    rows = [
        ["2024-01-03", "09:00:00", "CNYH4", "CNY", 10.0, 10.5, 9.8, 10.2, 100, 1000, 20, 10.1, 0.3, 0.001],
        ["2024-01-03", "09:05:00", "CNYH4", "CNY", 10.2, 10.6, 10.1, 10.5, 200, 2000, 40, 10.3, 0.5, 0.001],
    ]
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("inner.csv", _csv_bytes(cols, rows))
    out = AhDataDS().fetch(tickers=["CNY"], tf="5min", start="2024-01-01", end="2024-02-01", path=str(p))
    d = out.data
    assert set(d["ticker"]) == {"CNY"}
    assert set(d["secid"]) == {"CNYH4"}
    assert list(d["close"].head(2)) == [10.2, 10.5]
