"""Отчёты: таблицы, parquet/CSV, HTML (тепловые карты), сводки для ноутбука."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import pandas as pd


def save_metrics(res: Any, out_dir: Path, name: str = "metrics") -> Path:
    """Метрики прогона (zero/with_costs) в JSON."""
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "zero": asdict(res.zero),
        "with_costs": asdict(res.with_costs),
    }
    p = out_dir / f"{name}.json"
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def save_trades(res: Any, out_dir: Path, name: str = "trades") -> Path:
    """Журнал сделок в parquet (тяжёлый артефакт — вне ноутбука)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"{name}.parquet"
    if res.trades is not None:
        res.trades.to_parquet(p, index=False)
    return p


def save_equity(res: Any, out_dir: Path, name: str = "equity") -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"{name}.csv"
    if res.equity_with_costs is not None:
        res.equity_with_costs.rename("equity_costs").to_csv(p)
    return p


def heatmap_html(grid_df: pd.DataFrame, title: str, out_path: Path) -> Path:
    """Тепловая карта перебора (метрика по сетке двух параметров) в HTML."""
    import plotly.graph_objects as go

    fig = go.Figure(
        data=go.Heatmap(
            z=grid_df.values,
            x=[str(v) for v in grid_df.columns],
            y=[str(v) for v in grid_df.index],
            colorscale="RdYlGn",
        )
    )
    fig.update_layout(
        title=title,
        xaxis_title=grid_df.columns.name or "",
        yaxis_title=grid_df.index.name or "",
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.write_html(out_path, include_plotlyjs="inline")
    return out_path


def verdict_summary(out: Any) -> str:
    """Краткий текст вердикта и его обоснования (для ноутбука и отчёта)."""
    v = out.verdict
    lines = [
        f"ВЕРДИКТ: {v.level}",
        f"  percentиль случайных путей: {v.percentile:.1f}",
        f"  deflated Sharpe: {v.deflated_sharpe:.3f}",
        f"  IS sharpe (zero/costs): {v.is_sharpe:.3f} / {out.is_metrics_costs.sharpe:.3f}",
        f"  OOS sharpe (zero/costs): {v.oos_sharpe_zero:.3f} / {v.oos_sharpe_costs:.3f}",
    ]
    lines += [f"  - {r}" for r in v.reasons]
    if out.controls_bypassed:
        lines.append("  ВНИМАНИЕ: контрольные испытания обойдены флагом!")
    lines.append(f"  проверено комбинаций: {out.grid_report.n_combinations_evaluated}"
                 f" (заявлено {out.grid_report.n_combinations_declared}, ошибок {out.grid_report.failures})")
    lines.append("  Дисклеймер: исторический бэктест, не торговая рекомендация.")
    return "\n".join(lines)
