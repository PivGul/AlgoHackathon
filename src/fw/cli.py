"""CLI `fw`: строго явные обязательные параметры, без значений по умолчанию.

  fw fetch    --source algopack --tickers <...> --tf <TF> --start <ДАТА> [--end <ДАТА>] [--datasets <...>]
  fw fetch    --source files    --path <ПУТЬ>
  fw backtest  --config configs/<имя>.yaml
  fw optimize  --config configs/<имя>.yaml --oos-from <ДАТА> [--allow-unverified-controls]
  fw controls  [--quick]
  fw notebook  --config configs/<имя>.yaml
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Any

import truststore
from dotenv import load_dotenv

from fw import __version__

truststore.inject_into_ssl()  # CA Мосбиржи/прокси из Windows-хранилища — до любых httpx-клиентов

load_dotenv()  # MOEX_ALGOPACK_KEY из .env (в gitignore)

logger = logging.getLogger("fw")


def _fail(msg: str) -> None:
    print(f"ОШИБКА: {msg}", file=sys.stderr)
    raise SystemExit(2)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fw", description=__doc__ or "fw")
    p.add_argument("--version", action="version", version=f"fw {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fetch", help="загрузить данные в кэш (сеть + ключ)")
    f.add_argument("--source", required=True)
    f.add_argument("--tickers", help="список тикеров через запятую (обязателен для algopack)")
    f.add_argument("--tf", help="таймфрейм (обязателен для algopack/files)")
    f.add_argument("--start", help="дата начала YYYY-MM-DD (обязательна)")
    f.add_argument("--end", help="дата конца YYYY-MM-DD")
    f.add_argument("--path", help="путь к файлу (для source files)")
    f.add_argument("--datasets", default="candles", help="candles,tradestats,orderstats,obstats")

    for name, help_ in [("backtest", "прогон стратегии по конфигу"), ("optimize", "перебор + вердикт")]:
        s = sub.add_parser(name, help=help_)
        s.add_argument("--config", required=True)
        s.add_argument("--cache-dir", default="data/cache")
    sub.choices["optimize"].add_argument("--oos-from", help="дата OOS (или в конфиге optimize.oos_from)")
    sub.choices["optimize"].add_argument(
        "--allow-unverified-controls", action="store_true",
        help="явный обход блокировки controls; помечается в отчёте",
    )

    c = sub.add_parser("controls", help="контрольные испытания фреймворка")
    c.add_argument("--quick", action="store_true")

    n = sub.add_parser("notebook", help="собрать ноутбук с результатами")
    n.add_argument("--config", required=True)
    n.add_argument("--out", default="notebooks")
    return p


def cmd_fetch(args: argparse.Namespace) -> int:
    from fw import config as fw_config
    from fw.data.load import fetch_files_to_cache, fetch_to_cache

    datasets = [d.strip() for d in args.datasets.split(",") if d.strip()]
    src_type = args.source.lower()
    if src_type == "files":
        if not args.path:
            _fail("fw fetch --source files требует --path <ПУТЬ_К_ФАЙЛУ>")
        out = fetch_files_to_cache(args.path)
        _write_result(out, None)
        return 0
    if src_type in ("files", "ahdata") and not args.path:
        _fail(f"fw fetch --source {src_type} требует --path <ПУТЬ_К_АРХИВУ>")
    if not args.tickers:
        _fail("fw fetch требует --tickers <ТИКЕРЫ> (по умолчанию ничего не подставляется)")
    if not args.tf:
        _fail("fw fetch требует --tf <ТАЙМФРЕЙМ>")
    if not args.start:
        _fail("fw fetch требует --start <ДАТА>")
    cfg = fw_config.Config(
        name=f"fetch-{src_type}",
        source=fw_config.SourceCfg(type=src_type, path=args.path, datasets=datasets),
        data=fw_config.DataCfg(
            tickers=[t.strip().upper() for t in args.tickers.split(",")],
            tf=args.tf,
            start=args.start,
            end=args.end,
        ),
        strategy=fw_config.StrategyCfg(name="breakout"),
    )
    _write_result(fetch_to_cache(cfg), cfg)
    return 0


def _maybe_resample(df: Any, cfg: Any) -> Any:
    """Ресемпл только если базовый ТФ данных мельче целевого (иначе данные уже готовы)."""
    import pandas as pd

    from fw.data.resample import parse_tf, resample_ohlcv

    target = parse_tf(cfg.data.tf)
    gaps = pd.to_datetime(df["timestamp"]).diff().dropna()
    base = gaps[gaps > pd.Timedelta(0)].median()
    if len(df) < 2 or base >= target:
        return None
    return resample_ohlcv(df, cfg.data.tf)


def _write_result(path: Path, _cfg) -> None:
    import json

    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    print(f"Кэш: {path}")
    print(f"  строк: {manifest['rows']}; качество: {manifest['quality']['n_problems']} проблем")
    for p in manifest["quality"]["problems"][:10]:
        print(f"    [{p['kind']}] {p['detail']}")
    for name, n in manifest.get("extra_datasets", {}).items():
        print(f"  {name}: {n} строк")


def cmd_backtest(args: argparse.Namespace) -> int:
    from fw import config as fw_config
    from fw.backtest import run_backtest
    from fw.data.load import read_cache
    from fw.strategies import STRATEGIES
    from fw.strategies.multidata import MultiData

    cfg = fw_config.load_config(args.config)
    df, _meta = read_cache(cfg, Path(args.cache_dir))
    _df = _maybe_resample(df, cfg)
    if _df is not None:
        df = _df
    md = MultiData(df)
    strategy_fn = STRATEGIES.get(cfg.strategy.name)
    try:
        entries, exits = strategy_fn(md, **cfg.strategy.params)
    except KeyError as e:
        _fail(
            f"Не хватает параметра(ов) стратегии {e}: заполните strategy.params в конфиге. "
            "fw backtest не подбирает параметры — это задача fw optimize."
        )
    from fw.backtest import Costs

    res = run_backtest(md, entries, exits, Costs.from_cfg(cfg.costs))
    out = Path("reports") / cfg.name
    from fw.reporting import save_equity, save_metrics, save_trades

    save_metrics(res, out)
    save_trades(res, out)
    save_equity(res, out)
    print(f"Кэш прочитан; прогон '{cfg.strategy.name}':")
    print(f"  zero  costs: sharpe={res.zero.sharpe:.3f} return={res.zero.total_return:.2%} "
          f"trades={res.zero.n_trades}")
    print(f"  real costs : sharpe={res.with_costs.sharpe:.3f} return={res.with_costs.total_return:.2%} "
          f"trades={res.with_costs.n_trades}")
    print(f"  отчёты: {out}")
    return 0


def cmd_optimize(args: argparse.Namespace) -> int:
    from fw import config as fw_config
    from fw.data.load import read_cache
    from fw.optimize import run_optimize
    from fw.reporting import verdict_summary
    from fw.strategies.multidata import MultiData

    cfg = fw_config.load_config(args.config)
    optimize_cfg = cfg.optimize
    if optimize_cfg is None:
        _fail("В конфиге нет блока optimize: задайте optimize.oos_from и пороги optimize.verdict.levels")
    if args.oos_from:
        assert optimize_cfg is not None
        cfg = cfg.model_copy(
            update={"optimize": optimize_cfg.model_copy(update={"oos_from": args.oos_from})}
        )
        optimize_cfg = cfg.optimize
    df, _meta = read_cache(cfg, Path(args.cache_dir))
    _df = _maybe_resample(df, cfg)
    if _df is not None:
        df = _df
    md = MultiData(df)
    out = run_optimize(
        md, cfg, allow_unverified_controls=bool(args.allow_unverified_controls)
    )
    outdir = Path("reports") / f"{cfg.name}-optimize"
    outdir.mkdir(parents=True, exist_ok=True)
    print(verdict_summary(out))
    import json
    from dataclasses import asdict

    from fw.reporting import save_metrics as _sm  # noqa: F401

    (outdir / "verdict.json").write_text(
        json.dumps(
            {
                "verdict": asdict(out.verdict),
                "best_params": out.is_best_params,
                "n_combinations": out.grid_report.n_combinations_evaluated,
                "controls_bypassed": out.controls_bypassed,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"  отчёты: {outdir}")
    return 0


def cmd_controls(args: argparse.Namespace) -> int:
    from fw.controls import run_all

    status = run_all(quick=args.quick)
    for check in status["checks"]:
        mark = "OK " if check["passed"] else "FAIL"
        print(f"  [{mark}] {check['name']}: {check['detail']}")
    print(f"Итог: {'ЗЕЛЁНЫЙ' if status['passed'] else 'КРАСНЫЙ'} ({status['mode']})")
    return 0 if status["passed"] else 1


def cmd_notebook(args: argparse.Namespace) -> int:
    from fw.notebook_build import build_notebook

    path = build_notebook(args.config, Path(args.out))
    print(f"Ноутбук собран: {path}")
    print("  (исполните: jupyter nbconvert --to notebook --execute <файл> --inplace)")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = build_parser().parse_args(argv)
    handlers = {
        "fetch": cmd_fetch,
        "backtest": cmd_backtest,
        "optimize": cmd_optimize,
        "controls": cmd_controls,
        "notebook": cmd_notebook,
    }
    from fw.errors import FwError

    try:
        return handlers[args.cmd](args)
    except FwError as e:
        _fail(str(e))
    except FileNotFoundError as e:
        _fail(str(e))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
