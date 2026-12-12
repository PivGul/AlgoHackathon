"""Сборка ноутбука исследования из 8 обязательных разделов (ТЗ).

Ноутбук исполняется с нуля (nbconvert --execute) и воспроизводит результат
из кэша + конфига. Перед коммитом — сканер секретов (fw.secrets),
тяжёлые артефакты — parquet/HTML рядом.
"""

from __future__ import annotations

import json as _json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import nbformat as _nb  # поставляется с nbconvert


def notebook_code(cfg_path: str, seed: int) -> str:
    """Единый код ноутбука: читает кэш, воспроизводит прогон и вердикт."""
    return '''\
# {title}

import json, random, sys
from datetime import datetime
from pathlib import Path

_ROOT = Path.cwd() if (Path.cwd() / "src").exists() else Path.cwd().parent
sys.path.insert(0, str(_ROOT / "src"))
import os as _os
_os.chdir(_ROOT)

import numpy as np
import pandas as pd

from fw import __version__
from fw import config as fw_config
from fw.data.load import read_cache
from fw.data.resample import parse_tf, resample_ohlcv
from fw.strategies import STRATEGIES
from fw.strategies.multidata import MultiData
from fw.optimize import run_optimize
from fw.optimize.optimizer import evaluate_grid, split_is_oos
from fw.reporting import save_metrics, save_trades, verdict_summary

SEED = {seed}
CONFIG_PATH = {cfg_path!r}
random.seed(SEED); np.random.seed(SEED)

cfg = fw_config.load_config(CONFIG_PATH)
print("Конфиг:", cfg.name)

# --- 2. Конфиг (без секретов) ---
import yaml
display(yaml.safe_load(Path(CONFIG_PATH).read_text(encoding="utf-8")))

# --- 3. Данные: источник, инструменты, период, качество ---
df, meta = read_cache(cfg, Path("data/cache"))
# ресемпл только если базовый тф данных мельче целевого
_m = pd.to_datetime(df["timestamp"]).diff().dropna()
_base = _m[_m > pd.Timedelta(0)].median() if len(_m) else None
if _base is not None and pd.Timedelta(_base) < parse_tf(cfg.data.tf):
    df = resample_ohlcv(df, cfg.data.tf)
md = MultiData(df)
print("Источник:", cfg.source.type, "| тикеры:", cfg.data.tickers, "| tf:", cfg.data.tf)
print("Строк:", len(df), "| период:", df["timestamp"].min(), "…", df["timestamp"].max())
problems = meta["manifest"]["quality"]["problems"]
if problems:
    display(pd.DataFrame(problems))
else:
    print("Проблем качества не зафиксировано.")

# --- 4. Статус контрольных испытаний ---
status_path = Path("data/controls_status.json")
if status_path.exists():
    display(json.loads(status_path.read_text(encoding="utf-8")))
else:
    print("КОНТРОЛИ НЕ ПРОГОНЕНЫ — вердикт недоступен")

# --- 5. Перебор и поправка на множественные проверки ---
print("Проверено комбинаций:", cfg.n_combinations)

# --- 6–7. Результаты, вердикт ---
out = run_optimize(md, cfg)
print(verdict_summary(out))

# --- 8. Дисклеймер ---
print("Дисклеймер: исторический бэктест, не торговая рекомендация.\\n"
      "Прошлые результаты не гарантируют будущих.")
'''.format(
        title="Заголовок задаётся при сборке (seed и версия fw — из ядра)",
        seed=seed,
        cfg_path=cfg_path,
    )


def metadata_cell(cfg: Any, commit_hash: str, seed: int, *, fw_version: str) -> str:
    return _json.dumps(
        {
            "исследование": cfg.name,
            "дата": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "версия_fw": fw_version,
            "коммит": commit_hash,
            "seed": seed,
        },
        ensure_ascii=False,
    )


def build_notebook(cfg_path: str, out_dir: Path, commit_hash: str = "unknown") -> Path:
    from fw import __version__ as fw_version
    from fw import config as fw_config

    cfg = fw_config.load_config(cfg_path)
    nb = _nb.v4.new_notebook()
    nb.metadata["fw"] = {
        "config_no_secrets": cfg.model_dump(),
        "commit": commit_hash,
        "seed": cfg.seed,
        "fw_version": fw_version,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    # формат по ТЗ: NN_краткое_название.ipynb — следующий свободный номер
    existing = [p.name for p in out_dir.glob("*.ipynb")] if out_dir.exists() else []
    nn = 1
    for name in existing:
        parts = name.split("_", 1)
        if parts and parts[0].isdigit():
            nn = max(nn, int(parts[0]) + 1)
    title = f"Исследование: {cfg.name} (seed {cfg.seed}, fw {fw_version})"
    nb.cells = [
        _nb.v4.new_markdown_cell(f"# {title}"),
        _nb.v4.new_markdown_cell(
            "Разделы по ТЗ: 1) шапка 2) конфиг 3) данные 4) контролы 5) перебор "
            "6) результаты IS/OOS 7) вердикт 8) дисклеймер."
        ),
        _nb.v4.new_code_cell(notebook_code(cfg_path, seed=cfg.seed)),
    ]
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{nn:02d}_{cfg.name}.ipynb"
    _nb.write(nb, str(out))
    return out
