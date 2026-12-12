"""Вердикт: поправка на размер перебора обязательна (инвариант 2).

Правила:
  * paths_percentile — процентиль IS-шарпа стратегии среди случайных путей
    той же плотности входов (n_paths путей, seed фиксирован);
  * deflated_sharpe — Deflated Sharpe Ratio (Bailey & López de Prado, 2014)
    с учётом числа проверенных комбинаций (trials);
  * oos_consistency — деградация шарпа OOS против IS при одном финальном прогоне.

Уровни NONE/WEAK/MODERATE/STRONG берутся ТОЛЬКО из порогов конфига
(verdict.levels обязателен, значения по умолчанию не подставляются).
Любой вердикт требует зелёных контрольных испытаний (fw.controls) —
инвариант, проверяемый вызывающим слоем (fw.optimize.run_optimize).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass
class VerdictOutput:
    level: str  # NONE/WEAK/MODERATE/STRONG
    percentile: float  # процентиль среди случайных путей IS
    deflated_sharpe: float
    is_sharpe: float
    oos_sharpe_zero: float = float("nan")
    oos_sharpe_costs: float = float("nan")
    oos_decay: float | None = None
    reasons: list[str] = field(default_factory=list)


def paths_percentile(
    is_data: Any,
    strategy_fn: Any,
    n_paths: int,
    seed: int,
    min_entries: int = 10,
) -> float:
    """Процентиль IS-шарпа стратегии (без издержек) среди случайных путей.

    Случайные пути: входы со случайной решёткой той же плотности, удержание —
    средней длиной удержания стратегии. Процентиль = доля путей с шарпом ниже.
    """
    from fw.backtest import Costs, run_backtest

    entries, exits = strategy_fn(is_data)
    close = is_data.wide("close")
    density = float(np.asarray(entries).mean())
    res = run_backtest(is_data, entries, exits, Costs())
    if res.zero.n_trades < min_entries:
        return 0.0
    strat_sharpe = res.zero.sharpe
    hold = mean_holding(entries, exits)
    rng = np.random.default_rng(seed)
    random_sharpes: list[float] = []
    for _ in range(n_paths):
        r_entries = _random_entries(close, density, rng)
        r_exits = _hold_exits(r_entries, int(hold) if hold else 1)
        pf = run_backtest(is_data, r_entries, r_exits, Costs())
        if pf.zero.n_trades > 0 and pf.zero.sharpe == pf.zero.sharpe:
            random_sharpes.append(pf.zero.sharpe)
    if not random_sharpes:
        return 0.0
    return float((np.asarray(random_sharpes) < strat_sharpe).mean() * 100.0)


def _random_entries(close, density: float, rng: np.random.Generator):
    import pandas as pd

    return pd.DataFrame(
        rng.random(close.shape) < density, index=close.index, columns=close.columns
    )


def _hold_exits(entries, hold: int):
    """Выход через hold баров после входа (без выхода — фиксированное удержание)."""
    import pandas as pd

    exits = pd.DataFrame(False, index=entries.index, columns=entries.columns)
    acc = entries.copy()
    for _ in range(hold):
        acc = acc.shift(1, fill_value=False) | entries
    # выход в первом баре, когда позиция «созрела»
    exits = acc & ~acc.shift(-1, fill_value=False)
    return exits & ~entries.shift(1, fill_value=False)


def mean_holding(entries, exits) -> float | None:
    """Средняя длительность удержания в барах по паре сигналов."""
    idxs: list[int] = []
    arr_e = np.asarray(entries)
    arr_x = np.asarray(exits)
    rows_e = np.flatnonzero(arr_e.any(axis=1))
    rows_x = np.flatnonzero(arr_x.any(axis=1))
    if len(rows_x) == 0:
        return None
    ptr = 0
    for ei in rows_e:
        while ptr < len(rows_x) and rows_x[ptr] < ei:
            ptr += 1
        if ptr < len(rows_x):
            idxs.append(int(rows_x[ptr] - ei))
    if not idxs:
        return None
    return float(np.mean(idxs))


def deflated_sharpe(
    sr_best: float,
    sr_all: list[float],
    n_observations: int,
    n_trials: int,
    skew: float = 0.0,
    kurt: float = 3.0,
) -> float:
    """Упрощённый DSR: Z-оценка против квантиля максимума шарпа за n_trials."""
    if not sr_all or len(sr_all) < 2 or n_observations < 2:
        return float("nan")
    sd = float(np.std(sr_all, ddof=1))
    if sd <= 0 or math.isnan(sd):
        return float("nan")
    gamma = ppf(1.0 - 1.0 / max(n_trials, 2))
    # упрощение: ожидаемый максимум n стандартных нормальных ≈ γ(q)×sd
    e_max_sr = sd * gamma
    sr = (sr_best - e_max_sr) * math.sqrt(n_observations - 1)
    denom = math.sqrt(max(1.0, kurt - 1 + skew * skew * (2 * kurt - 3) / max(1, n_observations)))
    return float(sr / denom)


def ppf(p: float) -> float:
    """Квантиль нормального распределения (аппроксимация Acklam)."""
    a = [-39.69683028665376, 220.9460984245205, -275.9285104469687,
         138.3577518672690, -30.66479806614716, 2.506628277459239]
    b = [-54.47609879822406, 161.5858368580409, -155.6989798598866,
         66.80131188771972, -13.28068155288572]
    c = [-7.784894002430293e-03, -0.3223964580411365, -2.400757739055822,
         -2.549732539343734, 4.377852100238977, 2.938163625535632]
    d = [7.784695701824559e-03, 0.3224671290700398, 2.445134137142996, 3.754408661907416]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        x = ((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]
        x /= ((d[0] * q + d[1]) * q + d[2]) * q + d[3] * q + 1
    elif p <= phigh:
        q = p - 0.5
        r = q * q
        x = ((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]
        x *= q / ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4] * r + 1)
    else:
        q = math.sqrt(-2 * math.log(1 - p))
        x = -((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q - c[5]
        x /= ((d[0] * q + d[1]) * q + d[2]) * q + d[3] * q + 1
    return x


def decide_level(percentile: float, dsr: float, levels: Any, oos_decay: float | None = None) -> str:
    """Уровень вердикта по порогам уровня из конфига; OOS-деградация режет до NONE."""
    ok = lambda lvl: percentile >= lvl and dsr >= levels.min_deflated_sharpe  # noqa: E731
    if not ok(levels.WEAK):
        return "NONE"
    level = "WEAK"
    if ok(levels.MODERATE):
        level = "MODERATE"
    if ok(levels.STRONG):
        level = "STRONG"
    if levels.max_oos_decay is not None and oos_decay is not None and oos_decay > levels.max_oos_decay:
        return "NONE"
    return level
