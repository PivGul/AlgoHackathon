"""Оптимизация + вердикт: связка слоёв (controls → IS-грид → вердикт → OOS-финал)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from fw.config import Config

logger = logging.getLogger(__name__)
_BYPASS_MARK = "КОНТРОЛИ ОБХОДЯТ ФЛАГ: отчёт помечен allow_unverified_controls=True"


@dataclass
class OptimizeOutput:
    """Полный результат optimize: всё, что попадает в ноутбук и отчёт."""

    grid_report: Any  # GridReport
    is_best_params: dict[str, Any]
    is_metrics_zero: Any
    is_metrics_costs: Any
    oos_metrics_zero: Any
    oos_metrics_costs: Any
    verdict: Any  # VerdictOutput
    controls_bypassed: bool = False
    warnings: list[str] = field(default_factory=list)


def run_optimize(
    multidata: Any,
    cfg: Config,
    allow_unverified_controls: bool = False,
) -> OptimizeOutput:
    """Полный маршрут. OOS открывается ровно ОДНИМ финальным прогоном."""
    from fw.controls import requires_green_or_flag
    from fw.optimize.optimizer import evaluate_grid, split_is_oos
    from fw.strategies import STRATEGIES
    from fw.verdict import apply as apply_verdict
    from fw.verdict.verdict import deflated_sharpe, paths_percentile

    requires_green_or_flag(allow_unverified_controls)
    if cfg.optimize is None:
        from fw.errors import ConfigError

        msg = "В конфиге нет блока optimize (metric/oos_from/verdict) — optimize невозможен"
        raise ConfigError(msg)

    strategy_fn = STRATEGIES.get(cfg.strategy.name)
    is_data, oos_data, _ = split_is_oos(multidata, cfg.optimize.oos_from)

    # --- отбор параметров: только IS (OOS-объект не используется) ---
    combos, grid_report = evaluate_grid(is_data, cfg, cfg.optimize.metric)
    best = max(combos, key=lambda c: c.metric)
    best_params = {**cfg.strategy.params, **best.params}

    res_is = _run_with_fn(is_data, cfg, strategy_fn, best_params)
    sr_all = [c.metric for c in combos]

    # --- поправка на размер перебора ---
    percentile = paths_percentile(
        is_data, _bind(strategy_fn, best_params), cfg.optimize.verdict.n_paths, cfg.seed
    )
    close = is_data.wide("close")
    n_obs = len(close)
    dsr = deflated_sharpe(res_is.zero.sharpe, sr_all, n_obs, cfg.n_combinations)

    # --- OOS: один финальный вызов ---
    res_oos = _run_with_fn(oos_data, cfg, strategy_fn, best_params)
    oos_decay = None
    if res_is.zero.sharpe and res_oos.zero.sharpe == res_oos.zero.sharpe and res_is.zero.sharpe != 0:
        oos_decay = 1.0 - res_oos.zero.sharpe / res_is.zero.sharpe

    verdict = apply_verdict(
        percentile=percentile,
        dsr=dsr,
        is_sharpe=res_is.zero.sharpe,
        oos_sharpe_zero=res_oos.zero.sharpe,
        oos_sharpe_costs=res_oos.with_costs.sharpe,
        oos_decay=oos_decay,
        levels=cfg.optimize.verdict.levels,
        extra_rules=cfg.optimize.verdict.extra_rules,
    )
    return OptimizeOutput(
        grid_report=grid_report,
        is_best_params=best_params,
        is_metrics_zero=res_is.zero,
        is_metrics_costs=res_is.with_costs,
        oos_metrics_zero=res_oos.zero,
        oos_metrics_costs=res_oos.with_costs,
        verdict=verdict,
        controls_bypassed=allow_unverified_controls,
        warnings=([_BYPASS_MARK] if allow_unverified_controls else []),
    )


def _bind(strategy_fn, params: dict) -> Any:
    import functools

    return functools.partial(strategy_fn, **params)


def _run_with_fn(data: Any, cfg: Config, strategy_fn, params: dict[str, Any]):
    from fw.optimize.optimizer import run_on

    return run_on(data, cfg, strategy_fn, params)


def _random_walk_check(cfg: Config, df_any, quick: bool) -> Any:
    """Вспомогательный вызов для fw.controls: вердикт на случайном блуждании."""
    from fw.strategies.multidata import MultiData

    md = MultiData(df_any)
    cfg_test = cfg.model_copy(deep=True)
    dates = md.wide("close").index
    assert cfg_test.optimize is not None
    cfg_test.optimize.oos_from = str(dates[int(len(dates) * 0.7)])
    out = run_optimize(md, cfg_test, allow_unverified_controls=True)
    return out.verdict
