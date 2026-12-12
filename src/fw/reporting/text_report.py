"""Человекочитаемый текстовый отчёт исследования (report.md) рядом с verdict.json.

Состав — точно по ТЗ: шапка, конфиг без секретов, данные и качество,
статус контролов, перебор, результаты IS/OOS при двух издержках, вердикт
с объяснением, дисклеймер. Числа — только из реальных прогонов.
"""

from __future__ import annotations

import json
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fw import __version__

if TYPE_CHECKING:
    from fw.config import Config


def write_text_report(
    verdict_dir: Path,
    cfg: Config,
    quality: dict[str, Any] | None = None,
    controls: dict[str, Any] | None = None,
) -> Path:
    """Собрать report.md из вердикта (verdict.json в verdict_dir) и контекста."""
    verdict_dir = Path(verdict_dir)
    vpath = verdict_dir / "verdict.json"
    if not vpath.exists():
        msg = f"report.md: нет {vpath}"
        raise FileNotFoundError(msg)
    payload = json.loads(vpath.read_text(encoding="utf-8"))
    v = payload["verdict"]

    lines: list[str] = []
    lvl = v["level"]
    emoji = {"NONE": "⛔", "WEAK": "🟡", "MODERATE": "🟠", "STRONG": "✅"}
    lines.append(f"# {cfg.name}: текстовый отчёт")
    lines.append("")
    lines.append(f"*Сформировано: {datetime.now(timezone.utc).isoformat(timespec='seconds')}"
                 f" · fw {__version__} · python {platform.python_version()}"
                 f" · seed {cfg.seed}*")
    lines.append("")
    lines.append(f"## Вердикт: {emoji.get(lvl, '•')} {lvl}")
    lines.append("")
    lines.append("| показатель | значение |")
    lines.append("|---|---:|")
    lines.append(f"| Уровень вердикта | **{lvl}** |")
    lines.append(f"| Процентиль среди случайных путей (IS) | {v['percentile']:.1f} % |")
    lines.append(f"| Deflated Sharpe Ratio | {v['deflated_sharpe']:.3f} |")
    lines.append(f"| Sharpe IS (без издержек) | {v['is_sharpe']:.3f} |")
    lines.append(f"| Sharpe OOS (без издержек) | {v['oos_sharpe_zero']:.3f} |")
    lines.append(f"| Sharpe OOS (с издержками) | {v['oos_sharpe_costs']:.3f} |")
    if v.get("oos_decay") is not None:
        lines.append(f"| Деградация OOS против IS | {v['oos_decay']:.2f} |")
    lines.append(f"| Проверено комбинаций | {payload.get('n_combinations', '—')} |")
    lines.append("")

    bp = payload.get("best_params") or {}
    lines.append("### Лучшие параметры подбора (IS)")
    lines.append("")
    for k, val in sorted(bp.items()):
        lines.append(f"- `{k}` = {val!r}")
    lines.append("")

    lines.append("### Почему такой вердикт")
    lines.append("")
    for r in v.get("reasons", []):
        lines.append(f"- {r}")
    lines.append("")

    lines.append("### Данные")
    lines.append("")
    lines.append(f"- Источник: `{cfg.source.type}` · инструменты: "
                 f"{', '.join('`' + t + '`' for t in cfg.data.tickers)} · таймфрейм: `{cfg.data.tf}`")
    lines.append(f"- Период: {cfg.data.start} … {cfg.data.end or 'до конца данных'}")
    lines.append(f"- OOS-граница: `{cfg.optimize.oos_from if cfg.optimize else '—'}`")
    if quality:
        lines.append(f"- Проблем качества зафиксировано: {quality.get('n_problems', '—')}")
        for p_ in (quality.get("problems") or [])[:10]:
            lines.append(f"  - [{p_.get('kind')}] {p_.get('detail')}")
    lines.append("")

    lines.append("### Контрольные испытания фреймворка")
    lines.append("")
    if controls:
        mark = "✅ зелёные" if controls.get("passed") else "⚠️ не зелёные"
        lines.append(f"- Статус: {mark} ({controls.get('mode', '?')}, fw {controls.get('fw_version', '?')})")
        for check in controls.get("checks", []):
            ok = "OK" if check.get("passed") else "FAIL"
            lines.append(f"  - [{ok}] {check.get('name')}: {check.get('detail')}")
    else:
        lines.append("- Статус неизвестен: файл контрола не найден")
    lines.append("")
    if payload.get("controls_bypassed"):
        lines.append("> **ВНИМАНИЕ:** контрольные испытания обходились флагом "
                     "`--allow-unverified-controls` — вердикт менее надёжен.")
        lines.append("")

    lines.append("### Издержки")
    lines.append("")
    c = cfg.costs
    fut = c.futures
    fut_txt = ""
    if fut:
        fut_txt = (f"; фьючерсы: стоимость пункта {fut.point_value}, "
                   f"шаг цены {fut.price_step}, контракт {fut.contract_size}")
    lines.append(f"- Комиссия {c.fees:.4g} · проскальзывание {c.slippage:.4g} · "
                 f"fixed {c.fixed_fees:.4g}{fut_txt}")
    lines.append("- Вердикт учитывает результат и при нулевых, и при заданных издержках.")
    lines.append("")

    lines.append("### Дисклеймер")
    lines.append("")
    lines.append("Исторический бэктест, не торговая рекомендация. Прошлые результаты "
                 "не гарантируют будущих. AlgoPack — данные и аналитика, а не исполнение заявок.")
    lines.append("")

    out = verdict_dir / "report.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out
