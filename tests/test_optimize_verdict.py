"""Инвариант 1 (OOS-изоляция), инвариант 2 (поправка), вердикт."""

from __future__ import annotations

import pytest
from tests.conftest import make_ohlcv


def _split() -> tuple:
    from fw.optimize.optimizer import split_is_oos
    from fw.strategies.multidata import MultiData

    md = MultiData(make_ohlcv(n=400))
    return split_is_oos(md, "2024-01-10")


def test_oos_физически_отделён() -> None:
    is_data, oos_data, oos_start = _split()
    is_max = is_data.wide("close").index.max()
    assert is_max < oos_start
    assert oos_data.wide("close").index.min() >= oos_start


def test_oos_уверен_граница() -> None:
    from fw.optimize.optimizer import split_is_oos
    from fw.strategies.multidata import MultiData

    md = MultiData(make_ohlcv(n=50))
    with pytest.raises(ValueError, match="вне периода"):
        split_is_oos(md, "2023-01-01")


def test_oos_объект_не_попадает_в_выбор_параметров() -> None:
    """Грид-оценка работает только на ИС-объекте: подаём IS — она не знает об OOS."""
    from fw.config import verdict_levels_preset
    from fw.optimize.optimizer import evaluate_grid

    is_data, _, _ = _split()
    cfg = verdict_levels_preset(
        strategy=("sma_cross", {"fast": [{"window": 5}, {"window": 10}], "slow": [{"window": 20}]}),
        n_paths=10,
    )
    cfg = cfg.model_copy(update={"optimize": cfg.optimize.model_copy(update={"oos_from":  "2024-01-10"})})
    combos, report = evaluate_grid(is_data, cfg, "sharpe")
    assert report.n_combinations_evaluated == 2  # 2×1 сетка
    assert len(combos) >= 1


def test_верdict_уровни_пороги() -> None:
    from fw.config import VerdictLevels
    from fw.verdict.verdict import decide_level

    lv = VerdictLevels(WEAK=80, MODERATE=90, STRONG=99, min_deflated_sharpe=0.5, max_oos_decay=None)
    assert decide_level(70, 1.0, lv) == "NONE"
    assert decide_level(85, 1.0, lv) == "WEAK"
    assert decide_level(95, 1.0, lv) == "MODERATE"
    assert decide_level(100, 2.0, lv) == "STRONG"
    lv2 = VerdictLevels(WEAK=80, MODERATE=90, STRONG=99, min_deflated_sharpe=2.0)
    assert decide_level(95, 1.0, lv2) == "NONE"


def test_дср_снижается_с_ростом_перебора() -> None:
    from fw.verdict.verdict import deflated_sharpe

    rng = [0.2 + i * 0.01 for i in range(50)]
    dsr_small = deflated_sharpe(0.8, rng, 1000, 10)
    dsr_big = deflated_sharpe(0.8, rng, 1000, 10_000)
    assert dsr_small == dsr_small  # не NaN
    assert dsr_big < dsr_small


def test_процентиля_случайных_путей() -> None:

    from fw.backtest import Costs, run_backtest
    from fw.strategies.multidata import MultiData
    from fw.verdict.verdict import mean_holding, paths_percentile

    df = make_ohlcv(n=600, seed=8)
    md = MultiData(df)
    md.wide("close")

    # заведомо хорошая стратегия на растущем ряде: вход после просадки
    def dip_buy(data):
        c = data.wide("close")
        entries = c.pct_change() < -0.005
        entries = entries & ~entries.shift(1, fill_value=False)
        exits = c.pct_change() > 0.0
        return entries.fillna(False), exits.fillna(False)

    e, x = dip_buy(md)
    run_backtest(md, e, x, Costs())
    pct = paths_percentile(md, dip_buy, n_paths=40, seed=42, min_entries=5)
    assert 0.0 <= pct <= 100.0
    hold = mean_holding(e, x)
    assert hold is None or hold > 0
