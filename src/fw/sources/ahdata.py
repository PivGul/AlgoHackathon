"""Источник ahdata.ru (Algopack Historical) — месячные архивы датасетов AlgoPack.

Изучено на сайте (не из памяти):
  * POST /authenticate с form-полем token (AlgoPack APIKEY) → сессионная cookie GAESA;
  * GET /api/dataset_months/<dataset> → список доступных месяцев (year_month);
  * GET /api/files?dataset=<dataset> → список архивов {files: [{id, filename, dataset, year_month}...]};
  * GET /download?dataset_path=<d>&year_month=<ym> → JSON {download_url};
  GET /download?file_ids=<ids> → прямая отдача выбранных архивов.

Доступные сочетания (по сайту, свойство datasetAvailability):
  candles:     stocks {1min,5min,10min,15min,30min,1h,1d}; futures {5min,1d}
  futoi:       futures {5min,1d}
  hhi:         stocks/fx/futures {1d}
  tradestats/orderstats/obstats: stocks и futures {5min,1d}

Название датасета = <assets>.<tf>, например stocks.1h, futures.5min.

ВАЖНО: аутентификация отправяет MOEX_ALGOPACK_KEY на ahdata.ru — сторонний
сервис. Реальные запросы выполняются только после явного согласия
пользователя (fw.ahdata.AhDataClient(allow_send_key=True)).
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    pass

BASE = "https://ahdata.ru"

DATASET_COMBINATIONS: dict[str, list[str]] = {
    "candles": ["stocks.1min", "stocks.5min", "stocks.10min", "stocks.15min",
                "stocks.30min", "stocks.1h", "stocks.1d", "futures.5min", "futures.1d"],
    "futoi": ["futures.5min", "futures.1d"],
    "hhi": ["stocks.1d", "fx.1d", "futures.1d"],
    "tradestats": ["stocks.5min", "stocks.1d", "futures.5min", "futures.1d"],
    "orderstats": ["stocks.5min", "stocks.1d", "futures.5min", "futures.1d"],
    "obstats": ["stocks.5min", "stocks.1d", "futures.5min", "futures.1d"],
}


class AhDataError(RuntimeError):
    """Понятные ошибки источника ahdata."""


@dataclass
class AhDataClient:
    """HTTP-клиент сайта ahdata.ru. Секрет не покидает .env: читается здесь."""

    allow_send_key: bool = False  # согласие пользователя на отправку ключа на ahdata.ru
    _opener: Any = None
    _jar: Any = None

    def __post_init__(self) -> None:
        import http.cookiejar

        self._jar = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self._jar)
        )

    @property
    def authenticated(self) -> bool:
        return bool(list(self._jar))

    # --- внутренний транспорт ------------------------------------------------
    def _get(self, path: str, headers: dict[str, str] | None = None) -> Any:
        req = urllib.request.Request(  # noqa: S310 — всегда https://{BASE} https-схема
            f"{BASE}{path}", headers=headers or {})
        resp = self._opener.open(req, timeout=120)
        return resp

    def _get_json(self, path: str, headers: dict[str, str] | None = None) -> Any:
        resp = self._get(path, headers)
        payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        return payload

    # --- публичный API --------------------------------------------------------
    def authenticate(self, key: str | None = None) -> None:
        """POST /authenticate с AlgoPack-ключом. Ключ в логи/исключения не попадает."""
        if key is None:
            import os

            key = os.environ.get("MOEX_ALGOPACK_KEY", "")
        if not key:
            from fw.errors import MissingKeyError

            raise MissingKeyError.algopack()
        if not self.allow_send_key:
            raise AhDataError(
                "Отправка ключа на ahdata.ru требует явного согласия пользователя: "
                "AhDataClient(allow_send_key=True). Фактических запросов не выполнялось."
            )
        data = urllib.parse.urlencode({"token": key}).encode()
        req = urllib.request.Request(  # noqa: S310 — всегда https://{BASE}
            f"{BASE}/authenticate", data=data, method="POST", headers={}
        )
        self._opener.open(req, timeout=120)  # сессия остаётся в cookiejar

    def dataset_months(self, dataset: str) -> list[str]:
        """Список доступных месяцев датасета, например ['2024-01', ...]."""
        _check_dataset(dataset)
        payload = self._get_json(f"/api/dataset_months/{urllib.parse.quote(dataset)}")
        return list(payload)

    def list_files(self, dataset: str) -> list[dict[str, Any]]:
        """Список архивов: [{id, filename, dataset, year_month}, ...]."""
        _check_dataset(dataset)
        payload = self._get_json(f"/api/files?dataset={urllib.parse.quote(dataset)}")
        return list(payload.get("files", []))

    def download(self, dataset: str, year_month: str, out_dir: Path) -> Path:
        """Скачать архив одного месяца через /download → {download_url}."""
        _check_dataset(dataset)
        payload = self._get_json(
            f"/download?dataset_path={urllib.parse.quote(dataset)}"
            f"&year_month={urllib.parse.quote(year_month)}"
        )
        url = payload.get("download_url")
        if not payload.get("success") or not url:
            raise AhDataError(f"ahdata /download не дал URL: {str(payload)[:200]}")
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        from fw.sources.ahdata_files import safe_filename

        target = out_dir / safe_filename(dataset, year_month)
        if not url.startswith("https://"):
            raise AhDataError(f"ahdata: неожиданный протокол ссылки {url[:30]}…")
        with urllib.request.urlopen(url, timeout=600) as resp, target.open("wb") as fh:  # noqa: S310
            fh.write(resp.read())
        return target


def _check_dataset(dataset: str) -> None:
    known = {c for combos in DATASET_COMBINATIONS.values() for c in combos}
    if dataset not in known:
        raise AhDataError(
            f"Неизвестный датасет ahdata '{dataset}'. "
            f"Формат <assets>.<tf>; известные: {sorted(known)}"
        )
