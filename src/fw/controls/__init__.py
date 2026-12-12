"""Контрольные испытания фреймворка (fw controls) на синтетических данных.
Ключ и реальные котировки НЕ нужны.

1. random_walk — случайное блуждание не получает вердикт выше WEAK.
2. planted_effect — заранее встроенный эффект найден.
3. lookahead_taint — подброшенный look-ahead ловится (тейнт-тест).

Пока статус не зелёный, optimize/verdict не выдают вердикт; обход — только
явным флагом --allow-unverified-controls (помечается в отчёте).
Статус хранится в data/controls_status.json.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from fw import __version__

if TYPE_CHECKING:
    from fw.config import Config as Config

STATUS_PATH = Path(os.environ.get("FW_CONTROLS_STATUS", "data/controls_status.json"))


# --- синтетические данные ---------------------------------------------------

def random_walk(n: int = 1500, seed: int = 7, start: float = 100.0) -> pd.DataFrame:
    """Стандартная схема OHLCV: случайное блуждание без встроенного эффекта."""
    rng = np.random.default_rng(seed)
    steps = rng.normal(0, 0.01, size=n)
    close = start * np.exp(np.cumsum(steps))
    open_ = np.concatenate([[start], close[:-1]])
    spread = np.abs(rng.normal(0, 0.002, size=n)) * close
    return _frame(start, n, open_, close, spread)


def planted_effect(n: int = 1500, seed: int = 11) -> pd.DataFrame:
    """Случайный ряд с ЗАВЕДОМО встроенной положительной автокорреляцией:
    шаг повторяет знак предыдущего с вероятностью 0.65 (+ маленький дрейф).
    Momentum-стратегия обязана такой эффект найти; next-bar исполнение
    это учитывает честно (без использования будущего)."""
    rng = np.random.default_rng(seed)
    signs = np.empty(n)
    signs[0] = 1.0
    for i in range(1, n):
        p_repeat = 0.65
        same = rng.random() < p_repeat
        signs[i] = signs[i - 1] if same else -signs[i - 1]
        if rng.random() < 0.5:  # независимое перемешивание старта знака не влияет
            pass
    steps = signs * rng.uniform(0.004, 0.008, size=n) + 0.001
    close = 100.0 * np.exp(np.cumsum(steps))
    open_ = np.concatenate([[100.0], close[:-1]])
    spread = np.abs(rng.normal(0, 0.001, size=n)) * close
    return _frame(100.0, n, open_, close, spread)


def _frame(start: float, n: int, open_, close, spread) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01 09:00", periods=n, freq="1h"),
            "ticker": "SYN",
            "open": open_,
            "high": np.maximum(open_, close) + spread,
            "low": np.minimum(open_, close) - spread,
            "close": close,
            "volume": np.full(n, 1000.0),
        }
    )


# --- испытания --------------------------------------------------------------

@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str


def check_random_walk(quick: bool = False) -> CheckResult:
    """Случайное блуждание НЕ должно получить вердикт выше WEAK."""
    from fw.config import verdict_levels_preset
    from fw.optimize import _random_walk_check

    cfg = verdict_levels_preset(
        strategy=(
            "sma_cross",
            {
                "fast": [{"window": 10}, {"window": 20}],
                "slow": [{"window": 30}, {"window": 60}],
            },
        ),
        n_paths=60 if quick else 200,
    )
    out = _random_walk_check(cfg, random_walk(), quick)
    return CheckResult(
        name="random_walk",
        passed=out.level in ("NONE", "WEAK"),
        detail=f"уровень на случайном блуждании: {out.level} (percentile={out.percentile:.1f})",
    )


def check_planted_effect(quick: bool = False) -> CheckResult:
    """Встроенный эффект находит: momentum на planted_effect (положительная
    автокорреляция) обгоняет случайные пути той же плотности входов."""
    from fw.strategies.multidata import MultiData
    from fw.verdict.verdict import paths_percentile

    md = MultiData(planted_effect())

    def momentum_plain(data, **params):
        # честная momentum-стратегия: вход после роста, выход после падения,
        # все сигналы только от данных ≤ t.
        close = data.wide("close")
        ret = close.pct_change()
        up = ret > 0
        down = ret < 0
        entries = up & ~up.shift(1, fill_value=False)
        exits = down & ~down.shift(1, fill_value=False)
        return entries.fillna(False), exits.fillna(False)

    pct = paths_percentile(md, momentum_plain, n_paths=30 if quick else 100, seed=3, min_entries=5)
    return CheckResult(
        name="planted_effect",
        passed=pct >= 90.0,
        detail=f"процентиль встроенного эффекта {pct:.1f} (порог 90)",
    )


class LookaheadSpy(Exception):
    """Сигнал зависел от будущих данных — тейнт-тест поймал."""


def check_lookahead(quick: bool = False) -> CheckResult:
    """Тейнт-тест: сигналы стратегии на барах ≤ t не должны зависеть от данных > t.

    Ловушка-стратегия (uses future) обязана быть поймана; честная — обязана пройти.
    Испытание зелёное, когда ловушка поймана и честная прошла.
    """
    from fw.strategies.multidata import MultiData

    df = random_walk()
    md = MultiData(df)

    def honest(data, **params):
        close = data.wide("close")
        sig = close > close.rolling(20).mean()
        return sig.fillna(False), sig.shift(1, fill_value=False).fillna(False)

    def look_ahead(data, **params):
        close = data.wide("close")
        sig = close.diff().shift(-1) > 0  # смотрит на будущее — нарушение
        return sig.fillna(False), sig.fillna(False).shift(1, fill_value=False)

    caught = taint_failure(md, look_ahead, horizon=10)
    honest_ok = not taint_failure(md, honest, horizon=10)
    return CheckResult(
        name="lookahead_taint",
        passed=bool(caught) and honest_ok,
        detail=f"ловушка найдена: {caught}; честная стратегия чиста: {honest_ok}",
    )


def taint_failure(data: Any, strategy_fn, horizon: int = 10) -> bool:
    """True, если сигналы стратегии меняются при порче будущих данных."""
    from fw.strategies.multidata import MultiData

    close = data.wide("close")
    e1, x1 = strategy_fn(data)
    poisoned = data.df.copy()
    last = close.index[-horizon]
    idx = poisoned["timestamp"] >= last
    poisoned.loc[idx, ["open", "high", "low", "close"]] *= 1.05
    mdp = MultiData(poisoned)
    e2, x2 = strategy_fn(mdp)
    # Инвариант 4: сигнал на баре t зависит только от данных ≤ t.
    # Порча начинается с бара last ⇒ неизменность требуется строго ДО last.
    before = close.index < last
    sig_changed = bool(
        (e1[before] != e2[before]).any().any() or (x1[before] != x2[before]).any().any()
    )
    return sig_changed


# --- статус и блокировки -----------------------------------------------------

def run_all(quick: bool = False) -> dict:
    """Прогнать испытания, сохранить статус, вернуть отчёт."""
    results = [
        check_random_walk(quick=quick),
        check_planted_effect(quick=quick),
        check_lookahead(quick=quick),
    ]
    ok = all(r.passed for r in results)
    status = {
        "passed": ok,
        "mode": "quick" if quick else "full",
        "fw_version": __version__,
        "python": sys.version.split()[0],
        "checks": [
            {"name": r.name, "passed": r.passed, "detail": r.detail} for r in results
        ],
    }
    STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATUS_PATH.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    return status


def load_status() -> dict | None:
    if not STATUS_PATH.exists():
        return None
    return json.loads(STATUS_PATH.read_text(encoding="utf-8"))


def requires_green_or_flag(allow_unverified: bool = False) -> None:
    """Блокирует optimize/verdict без зелёных controls. Инвариант неснимаемый
    флагом не отключается: обход всегда помечается в отчёте."""
    from fw.errors import ControlsNotVerifiedError

    if allow_unverified:
        return  # вызывающий обязан пометить отчёт
    status = load_status()
    if status and status.get("passed") and status.get("fw_version") == __version__:
        return
    raise ControlsNotVerifiedError()
