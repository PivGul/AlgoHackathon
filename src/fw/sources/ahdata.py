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

Имя датасета в API = <asset>.<dataset>.<tf> (из JS сайта: fullDatasetPath =
`${assetType}.${datasetType}.${validTimeframes[0]}`), например
stocks.tradestats.5min, futures.candles.1d. Хелпер ahdata_dataset_name()
строит имя из тройки.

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

class AhDataError(RuntimeError):
    """Понятные ошибки источника ahdata."""


def ahdata_dataset_name(dataset_type: str, asset: str, tf: str) -> str:
    """Имя датасета API: <asset>.<dataset_type>.<tf>, напр. stocks.tradestats.5min."""
    asset = asset.lower()
    tf = tf.lower()
    if dataset_type.lower() not in DATASET_ASSETS:
        raise AhDataError(
            f"Неизвестный тип датасета '{dataset_type}'. Доступно: {sorted(DATASET_ASSETS)}"
        )
    available = DATASET_ASSETS[dataset_type.lower()][asset]
    if tf not in available:
        raise AhDataError(
            f"{dataset_type}/{asset}: таймфрейм '{tf}' не доступен. Есть: {sorted(available)}"
        )
    return f"{asset}.{dataset_type}.{tf}"


DATASET_ASSETS: dict[str, dict[str, set[str]]] = {
    "candles": {
        "stocks": {"1min", "5min", "10min", "15min", "30min", "1h", "1d"},
        "futures": {"5min", "1d"},
    },
    "futoi": {"futures": {"5min", "1d"}},
    "hhi": {"stocks": {"1d"}, "fx": {"1d"}, "futures": {"1d"}},
    "tradestats": {"stocks": {"5min", "1d"}, "futures": {"5min", "1d"}},
    "orderstats": {"stocks": {"5min", "1d"}, "futures": {"5min", "1d"}},
    "obstats": {"stocks": {"5min", "1d"}, "futures": {"5min", "1d"}},
}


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
        return any(c.name == "session" for c in self._jar)

    # --- внутренний транспорт ------------------------------------------------
    def _get(self, path: str, headers: dict[str, str] | None = None) -> Any:
        req = urllib.request.Request(  # noqa: S310 — всегда https://{BASE} https-схема
            f"{BASE}{path}", headers=headers or {})
        resp = self._opener.open(req, timeout=120)
        return resp

    def _get_json(self, path: str, headers: dict[str, str] | None = None) -> Any:
        resp = self._get(path, headers)
        text = resp.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as e:
            raise AhDataError(
                f"ahdata {path}: ответ не JSON (обычно это значит, что сессия потеряна)"
            ) from e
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
        data = urllib.parse.urlencode({"jwt_token": key}).encode()
        req = urllib.request.Request(  # noqa: S310 — всегда https://{BASE}
            f"{BASE}/authenticate", data=data, method="POST", headers={}
        )
        self._opener.open(req, timeout=120)  # сессия остаётся в cookiejar
        if not self.authenticated:
            raise AhDataError(
                "ahdata: аутентификация не принята — сессионная cookie не получена. "
                "Проверьте validity ключа AlgoPack."
            )

    def dataset_months(self, dataset: str) -> list[str]:
        """Список доступных месяцев датасета, например ['2024-01', ...]."""
        _check_dataset(dataset)
        payload = self._get_json(f"/api/dataset_months/{urllib.parse.quote(dataset)}")
        if isinstance(payload, dict) and "months" in payload:
            return [str(m) for m in payload["months"]]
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
        if not url:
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


def download_files_by_ids(ids: list[int], out_path: Path, client: AhDataClient) -> Path:
    """Скачуть выбранные архивы (одним zip) в out_path. Только https."""
    query = "&".join(f"file_ids={i}" for i in ids) or f"file_ids={ids[0]}"
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    url = None
    with client._get(f"/download?{query}") as resp:
        ctype = resp.headers.get("Content-Type", "")
        if "json" in ctype:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            entries = payload.get("downloads", [])
            if not entries:
                raise AhDataError(f"ahdata /download не дал ссылок: {str(payload)[:200]}")
            downloaded: list[Path] = []
            for entry in entries:
                target = out_path.with_name(str(entry.get("filename", out_path.name)))
                url = entry.get("download_url")
                if not url:
                    raise AhDataError(f"ahdata: нет download_url у {entry}")
                _stream_to(url, target)
                downloaded.append(target)
            return downloaded[0] if downloaded else out_path
        else:
            # поток напрямую
            tmp = out_path.with_suffix(".part")
            with tmp.open("wb") as fh:
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    fh.write(chunk)
            tmp.replace(out_path)
            return out_path
    raise AhDataError("ahdata: непредвиденный формат ответа /download")



def _stream_to(url: str, target: Path, timeout: int = 600, max_attempts: int = 10) -> Path:
    """Скачивание с докачкой: при обрыве поток пересобирается с Range-смещением."""
    import http.client
    import time

    if not str(url).startswith("https://"):
        raise AhDataError(f"ahdata: неожиданный протокол ссылки {str(url)[:40]}…")
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    for attempt in range(1, max_attempts + 1):
        have = tmp.stat().st_size if tmp.exists() else 0
        headers = {"User-Agent": "fw-research/0.1"}
        if have:
            headers["Range"] = f"bytes={have}-"
        req = urllib.request.Request(  # noqa: S310 — https проверен выше
            url, headers=headers
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp, tmp.open("ab") as fh:  # noqa: S310
                code = resp.getcode()
                cl = resp.headers.get("Content-Length")
                if cl is not None and int(cl) and code == 206:
                    expect = have + int(cl)
                elif cl is not None and int(cl):
                    expect = int(cl)
                else:
                    expect = None
                if code == 200 and have:
                    fh.truncate(0)  # сервер игнорирует Range — начинаем заново
                    have = 0
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    fh.write(chunk)
            got = tmp.stat().st_size
            if expect is None or got >= expect:
                break
        except (http.client.IncompleteRead, ConnectionError, TimeoutError, OSError):
            if attempt >= max_attempts:
                raise
            time.sleep(min(2 * attempt, 30))
    tmp.replace(target)
    return target


def _check_dataset(dataset: str) -> None:
    parts = dataset.split(".")
    if len(parts) != 3 or dataset != ahdata_dataset_name(parts[1], parts[0], parts[2]):
        known = sorted(
            ahdata_dataset_name(dt, a, tf)
            for dt, assets in DATASET_ASSETS.items()
            for a, tfs in assets.items()
            for tf in tfs
        )
        raise AhDataError(
            f"Неизвестный датасет ahdata '{dataset}'. "
            f"Формат <asset>.<dataset_type>.<tf>; известные: {known[:8]}…"
        )
