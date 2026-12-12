"""Загрузка архива ahdata в стандартную схему (fetch-слой источника).

Архивы приходят (формат уточнит пользователь): пока поддержан вариант
«архив CSV с колонками Мосбиржи» — распаковка zip/csv.gz и стандартизация
через FilesDS-алиасы. Неизвестный формат даёт понятную ошибку с просьбой
указать формат архива.
"""

from __future__ import annotations

import gzip
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd


def safe_filename(dataset: str, year_month: str) -> str:
    """Безопасное имя файла архива (без путей и спецсимволов)."""
    ds = dataset.replace("/", "_").replace(":", "_")
    ym = "".join(ch for ch in year_month if ch.isalnum() or ch == "-")
    return f"ahdata_{ds}_{ym}.csv"


def read_archive(path: Path) -> pd.DataFrame:
    """Прочитать архив ahdata: .csv / .csv.gz / .zip → DataFrame."""
    import pandas as pd

    suffixes = "".join(path.suffixes).lower()
    if suffixes.endswith(".csv.gz") or suffixes.endswith(".csv"):
        if path.suffix.lower() == ".gz":
            fh_ctx = gzip.open(path, "rt", encoding="utf-8", errors="replace")
        else:
            fh_ctx = path.open("rt", encoding="utf-8", errors="replace")
        with fh_ctx as fh:
            return pd.read_csv(fh)
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith((".csv", ".csv.gz"))]
            if not names:
                raise ValueError(f"В архиве {path.name} нет CSV: {zf.namelist()[:5]}")
            with zf.open(names[0]) as fh:
                if names[0].lower().endswith(".gz"):
                    inner = gzip.open(fh, "rt", encoding="utf-8", errors="replace")
                    with inner:
                        return pd.read_csv(inner)
                return pd.read_csv(fh)
    raise ValueError(
        f"Формат архива {path.name} не распознан (candles/futoi/tradestats). "
        "Уточните формат и напишите загрузчик: fw/sources/ahdata_files.py"
    )
