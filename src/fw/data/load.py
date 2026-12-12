"""Кэш данных: fw fetch пишет parquet + manifest.json; исследования читают
ТОЛЬКО кэш (read_cache) — сеть и ключ им не нужны. Инвариант: ключ кэша
однозначно определяется источником и его параметрами — разные параметры,
другой кэш; совпадут с конфигом — тот же кэш.

Секреты в манифест не пишутся: конфиг не содержит ключей.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pandas as pd

if TYPE_CHECKING:
    from fw.config import Config

from fw.errors import FwError, SourceError
from fw.sources.base import validate_standard

logger = logging.getLogger("fw.data")

_KEY_LEN = 16


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def fetch_payload(files: dict[str, Any]) -> str:
    """Хэш кэш-ключа по словарю параметров источника (только публичных полей)."""
    # не про криптографию: нужен лишь стабильный ключ каталога кэша
    blob = json.dumps(files, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:_KEY_LEN]


def cache_key_for(cfg: Config) -> str:
    """Ключ кэша для конфига. Для files — по пути файла (без ТФ/тикеров:
    в кэше лежит весь файл, фильтрация по конфигу происходит на чтении)."""
    if cfg.source.type == "files":
        if not cfg.source.path:
            msg = "source.type=files требует source.path"
            raise FwError(msg)
        return fetch_payload({"v": 1, "source": "files", "path": str(cfg.source.path)})
    return fetch_payload(
        {
            "v": 1,
            "source": cfg.source.type,
            "tickers": list(cfg.data.tickers),
            "tf": cfg.data.tf,
            "start": str(cfg.data.start),
            "end": str(cfg.data.end) if cfg.data.end else None,
            "datasets": list(cfg.source.datasets or []),  # type: ignore[arg-type]
        }
    )


def _end_bound(end: str) -> pd.Timestamp:
    """Верхняя граница периода: конец дня end, включительно."""
    return pd.Timestamp(end) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)


def _manifest_common(data: pd.DataFrame, quality_report: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": 1,
        "created_utc": _now_iso(),
        "rows": len(data),
        "tickers": sorted(str(x) for x in data["ticker"].unique()),
        "quality": quality_report,
        "fw_version": _fw_version(),
    }


def _fw_version() -> str:
    from fw import __version__

    return __version__


def fetch_to_cache(cfg: Config, cache_dir: str | Path = "data/cache") -> Path:
    """Загрузить (сеть + ключ) и положить в кэш parquet + manifest.json."""
    from fw.sources import SOURCES
    from fw.sources.base import FetchResult

    src = SOURCES.get(cfg.source.type)()  # реестр хранит классы
    if cfg.source.type == "dataframe":
        msg = (
            "источник dataframe не кэшируется через fw fetch: он принимает готовый "
            "DataFrame из Python API. Для сетевой загрузки используйте algopack; "
            "для файла — files."
        )
        raise FwError(msg)
    kwargs: dict[str, Any] = {
        "tickers": list(cfg.data.tickers),
        "tf": cfg.data.tf,
        "start": str(cfg.data.start),
        "end": str(cfg.data.end) if cfg.data.end else None,
        "datasets": list(cfg.source.datasets or ["candles"]),  # type: ignore[arg-type]
    }
    if cfg.source.type in ("files", "ahdata"):
        kwargs["path"] = cfg.source.path
    result: FetchResult = src.fetch(**kwargs)
    return _write_cache(result, cfg, Path(cache_dir))


def fetch_files_to_cache(path: str, cache_dir: str | Path = "data/cache") -> Path:
    """CLI-путь для source=files: файл целиком в кэш, без ТФ/тикеров."""
    from fw.data.quality import check_quality
    from fw.sources.files import FilesDS

    result = FilesDS().fetch(tickers=[], tf="", start="", end=None, datasets=None, path=path)
    data = result.data.copy()
    data["timestamp"] = pd.to_datetime(data["timestamp"])
    data = data.sort_values(["ticker", "timestamp"]).reset_index(drop=True)
    quality = check_quality(data, "")
    manifest = {
        **_manifest_common(data, quality.to_report()),
        "source": {"type": "files", "path": path},
        "data": {"tickers": [], "tf": "", "start": "", "end": None},
        "extra_datasets": {},
    }
    key = fetch_payload({"v": 1, "source": "files", "path": str(path)})
    return _dump_cache(data, manifest, key, Path(cache_dir))


def _dump_cache(data: pd.DataFrame, manifest: dict[str, Any], key: str, cache_dir: Path) -> Path:
    d = cache_dir / key
    d.mkdir(parents=True, exist_ok=True)
    data.to_parquet(d / "data.parquet", index=False)
    (d / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return d


def _write_cache(result: Any, cfg: Config, cache_dir: Path) -> Path:
    from fw.data.quality import check_quality

    data = result.data.copy()
    validate_standard(data)
    data["timestamp"] = pd.to_datetime(data["timestamp"])
    lo = pd.Timestamp(str(cfg.data.start))
    mask = data["timestamp"] >= lo
    if cfg.data.end:
        mask &= data["timestamp"] <= _end_bound(str(cfg.data.end))
    data = data[mask]
    if data.empty:
        msg = (
            f"После фильтра {cfg.data.start}..{cfg.data.end or '—'} данных нет. "
            "Проверьте период и доступность источника по вашему тарифу."
        )
        raise SourceError(msg)
    data = data.sort_values(["ticker", "timestamp"]).reset_index(drop=True)

    quality = check_quality(data, cfg.data.tf)
    for p in quality.problems:
        logger.warning("ПРОБЛЕМА ДАННЫХ [%s]: %s", p["kind"], p["detail"])

    manifest = {
        **_manifest_common(data, quality.to_report()),
        "source": {
            "type": cfg.source.type,
            "datasets": list(cfg.source.datasets or ["candles"]),  # type: ignore[arg-type]
            "path": cfg.source.path,
        },
        "data": {
            "tickers": list(cfg.data.tickers),
            "tf": cfg.data.tf,
            "start": str(cfg.data.start),
            "end": str(cfg.data.end) if cfg.data.end else None,
        },
        "extra_datasets": {name: len(df) for name, df in result.extra.items()},
        "config_name": cfg.name,
    }
    return _dump_cache(data, manifest, cache_key_for(cfg), cache_dir)


def read_cache(cfg: Config, cache_dir: str | Path = "data/cache") -> tuple[pd.DataFrame, dict[str, Any]]:
    """Прочитать кэш по конфигу. Сети и ключа НЕ требует; кэша нет — понятная
    ошибка с командой fw fetch. Файлы-кэш фильтруются по тикерам и периоду."""
    cache_dir = Path(cache_dir)
    key = cache_key_for(cfg)
    d = cache_dir / key
    parquet = d / "data.parquet"
    if not parquet.is_file():
        msg = (
            f"Кэш не найден: {d}. Сначала выполните:\n"
            f"  fw fetch --source {cfg.source.type}"
            f"{' --tickers ' + ','.join(cfg.data.tickers) if cfg.source.type != 'files' else ''}"
            f"{' --tf ' + cfg.data.tf if cfg.source.type != 'files' else ''}"
            f" --start {cfg.data.start}" + (f" --end {cfg.data.end}" if cfg.data.end else "")
        )
        raise FwError(msg)
    manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    data = pd.read_parquet(parquet)
    data["timestamp"] = pd.to_datetime(data["timestamp"])
    validate_standard(data)
    mask = pd.Series(True, index=data.index)
    if cfg.source.type == "files":
        if cfg.data.tickers:
            mask &= data["ticker"].isin(cfg.data.tickers)
        lo = pd.Timestamp(str(cfg.data.start))
        mask &= data["timestamp"] >= lo
        if cfg.data.end:
            mask &= data["timestamp"] <= _end_bound(str(cfg.data.end))
        data = data[mask]
        if data.empty:
            got = sorted(str(x) for x in manifest.get("tickers", []))
            msg = (
                f"В кэше (файл {cfg.source.path}) нет данных для {cfg.data.start}.."
                f"{cfg.data.end or '—'} / {cfg.data.tickers}. В файле есть тикеры: {got[:20]}"
            )
            raise SourceError(msg)
        data = data.sort_values(["ticker", "timestamp"]).reset_index(drop=True)
    if cfg.source.type != "files":
        cached_tickers = manifest.get("data", {}).get("tickers")
        if cached_tickers is not None and set(cached_tickers) != set(cfg.data.tickers):
            msg = (
                f"Кэш {d} собран для тикеров {cached_tickers}, а конфиг требует "
                f"{list(cfg.data.tickers)}. Переделайте fw fetch с тем же набором."
            )
            raise FwError(msg)
    return data, {"manifest": manifest}
