"""Оптимизатор: сетка параметров, OOS физически недоступен до финального вызова.

Инвариант 1: период вне выборки (после oos_from) ФИЗИЧЕСКИ удаляется из
датасета на этапе отбора параметров; OOS открывается ровно ОДНИМ финальным
прогоном (fw/optimize/__init__.py::run_optimize).

Инвариант 2: для любого вердикта фиксируется число проверенных комбинаций
и делается поправка (verdict: paths_percentile + deflated_sharpe).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from itertools import product
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from fw.config import Config

logger = logging.getLogger(__name__)


@dataclass
class ComboResult:
    params: dict[str, Any]
    metric: float  # значение метрики на IS


@dataclass
class GridReport:
    """Сколько комбинаций проверено — обязательная часть вердикта и отчёта."""

    n_combinations_declared: int
    n_combinations_evaluated: int
    failures: int


def grid_points(params: dict[str, list[Any]]) -> list[dict[str, Any]]:
    names = list(params)
    return [dict(zip(names, point, strict=False)) for point in product(*(params[n] for n in names))]


def split_is_oos(multidata: Any, oos_from: str) -> tuple[Any, Any, Any]:
    """Разрез. OOS-объект никуда дальше не передаётся, кроме финального прогона."""
    import pandas as pd

    close = multidata.wide("close")
    oos_start = pd.Timestamp(oos_from)
    if not (close.index.min() < oos_start <= close.index.max()):
        msg = (
            f"oos_from={oos_from} вне периода данных "
            f"({close.index.min()}..{close.index.max()})"
        )
        raise ValueError(msg)
    is_ts = close.index[close.index < oos_start]
    oos_ts = close.index[close.index >= oos_start]
    return (
        multidata.slice_by_index(is_ts),
        multidata.slice_by_index(oos_ts),
        oos_start,
    )


def run_on(data: Any, cfg: Config, strategy_fn: Any, params: dict[str, Any]):
    """Один прогон стратегии (сигналы + vectorbt, next-bar). OOS сюда не подаётся."""
    from fw.backtest import Costs, run_backtest

    entries, exits = strategy_fn(data, **params)
    return run_backtest(
        data, entries, exits, Costs.from_cfg(cfg.costs),
        direction=int(cfg.strategy.params.get("direction", 0)),
    )


def evaluate_grid(
    is_data: Any, cfg: Config, metric_name: str = "sharpe"
) -> tuple[list[ComboResult], GridReport]:
    """Полный перебор сетки на ИС-данных. OOS-объект сюда не передаётся."""
    from fw.backtest.metrics import METRICS

    metric_fn = METRICS.get(metric_name)
    from fw.strategies import STRATEGIES

    strategy_fn = STRATEGIES.get(cfg.strategy.name)
    combos = grid_points(cfg.grid.params) if cfg.grid else [dict(cfg.strategy.params)]
    out: list[ComboResult] = []
    failures = 0
    for params in combos:
        merged = {**cfg.strategy.params, **params}
        try:
            res = run_on(is_data, cfg, strategy_fn, merged)
            value = metric_fn(res.with_costs)
            if value == value:  # отсев NaN
                out.append(ComboResult(params=merged, metric=float(value)))
            else:
                failures += 1
        except Exception as e:
            logger.debug("Комбинация %s: %s", params, e)
            failures += 1
    if not out:
        msg = "Ни одна комбинация сетки не дала метрики; проверьте данные, издержки и параметры"
        raise RuntimeError(msg)
    report = GridReport(
        n_combinations_declared=cfg.n_combinations,
        n_combinations_evaluated=len(combos),
        failures=failures,
    )
    return out, report
