"""Реестр правил вердикта + сборка вердикта."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fw.registry import Registry
from fw.verdict import verdict as _v

RULES: Registry = Registry("Правило вердикта")
RULES.register("paths_percentile")(_v.paths_percentile)
RULES.register("deflated_sharpe")(_v.deflated_sharpe)


@dataclass
class VerdictResult:
    output: _v.VerdictOutput


def apply(
    percentile: float,
    dsr: float,
    is_sharpe: float,
    oos_sharpe_zero: float,
    oos_sharpe_costs: float,
    oos_decay: float | None,
    levels: Any,
    extra_rules: list[str] | None = None,
) -> _v.VerdictOutput:
    level = _v.decide_level(percentile, dsr, levels, oos_decay)
    reasons: list[str] = []
    if level == "NONE":
        if percentile < levels.WEAK:
            reasons.append(
                f"процентиль {percentile:.1f} < порога WEAK {levels.WEAK:g} (случайные пути)"
            )
        elif dsr < levels.min_deflated_sharpe:
            reasons.append(
                f"deflated Sharpe {dsr:.3f} < порога {levels.min_deflated_sharpe:g}"
                " (эффект не переживает поправку на размер перебора)"
            )
        if (
            levels.max_oos_decay is not None
            and oos_decay is not None
            and oos_decay > levels.max_oos_decay
        ):
            reasons.append(
                f"деградация OOS {oos_decay:.2f} > порога {levels.max_oos_decay:g}"
                " (IS-результат не воспроизводится вне выборки)"
            )
    else:
        reasons.append(f"уровень {level}: процентиль {percentile:.1f}, DSR {dsr:.3f}")
    extra = extra_rules or []
    if extra:
        reasons.append(f"доп. правила зарегистрированы, но вызываются вызывающим кодом: {extra}")
    out = _v.VerdictOutput(
        level=level,
        percentile=percentile,
        deflated_sharpe=dsr,
        is_sharpe=is_sharpe,
        oos_sharpe_zero=oos_sharpe_zero,
        oos_sharpe_costs=oos_sharpe_costs,
        oos_decay=oos_decay,
        reasons=reasons,
    )
    return out


__all__ = ["RULES", "VerdictResult", "apply", "verdict"]
