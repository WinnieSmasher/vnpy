from __future__ import annotations

import argparse
from datetime import date
from importlib.util import find_spec
from pathlib import Path

import pandas as pd

from .config import load_config
from .data import LocalBarStore, download_bars
from .execution import ExecutionPlanner
from .factors import FactorSpec, evaluate_factor_decay
from .free_data import BaoStockDailyProvider, FreeDataPipeline
from .portfolio import PortfolioConfig, generate_targets
from .quality import check_bar_quality, save_quality_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m vnpy_pq")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor")

    download = sub.add_parser("download")
    download.add_argument("--symbols", required=True)
    download.add_argument("--start", required=True)
    download.add_argument("--end", required=True)
    download.add_argument("--config")
    download.add_argument("--source", choices=["akshare", "baostock"], default="akshare")

    bootstrap = sub.add_parser("bootstrap-free")
    bootstrap.add_argument("--start", required=True)
    bootstrap.add_argument("--end", required=True)
    bootstrap.add_argument("--symbols")
    bootstrap.add_argument("--limit", type=int, default=20)
    bootstrap.add_argument("--config")

    quality = sub.add_parser("quality")
    quality.add_argument("--symbols-file", required=True)
    quality.add_argument("--config")

    evaluate = sub.add_parser("evaluate")
    evaluate.add_argument("--config", required=True)

    rebalance = sub.add_parser("rebalance")
    rebalance.add_argument("--date", required=True)
    rebalance.add_argument("--config")
    rebalance.add_argument("--dry-run", action="store_true")

    backtest = sub.add_parser("backtest")
    backtest.add_argument("--config", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "doctor":
        modules = {name: bool(find_spec(name)) for name in ["baostock", "akshare", "tushare", "pandas", "pyarrow"]}
        print(modules)
        return 0

    config = load_config(getattr(args, "config", None))
    data_dir = Path(config["data_dir"])

    if args.command == "download":
        symbols = [item.strip() for item in args.symbols.split(",") if item.strip()]
        provider = BaoStockDailyProvider() if args.source == "baostock" else None
        paths = download_bars(symbols, args.start, args.end, data_dir, provider=provider)
        for path in paths:
            print(path)
        return 0

    if args.command == "bootstrap-free":
        symbols = None
        if args.symbols:
            symbols = [item.strip() for item in args.symbols.split(",") if item.strip()]
        pipeline = FreeDataPipeline(data_dir, provider=BaoStockDailyProvider())
        result = pipeline.bootstrap(
            start=args.start,
            end=args.end,
            symbols=symbols,
            limit=args.limit,
        )
        for symbol, report in zip(result.symbols, result.quality_reports, strict=True):
            status = "PASS" if report.passed else "FAIL"
            print(f"{symbol},{status},rows={report.row_count}")
        return 0

    if args.command == "quality":
        store = LocalBarStore(data_dir)
        symbols = Path(args.symbols_file).read_text(encoding="utf-8").splitlines()
        for symbol in symbols:
            if not symbol.strip():
                continue
            report = check_bar_quality(symbol, store.load(symbol))
            path = save_quality_report(report, data_dir, f"quality_{symbol.replace('.', '_')}")
            print(path)
        return 0

    if args.command == "evaluate":
        factor_df = pd.read_parquet(data_dir / "factors.parquet")
        returns_df = pd.read_parquet(data_dir / "forward_returns.parquet")
        reports = []
        for name in [col for col in factor_df.columns if col not in {"date", "symbol"}]:
            reports.append(evaluate_factor_decay(factor_df, returns_df, FactorSpec(name=name)).__dict__)
        report_dir = data_dir / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)
        path = report_dir / f"factor_eval_{date.today():%Y%m%d}.csv"
        pd.DataFrame(reports).to_csv(path, index=False)
        print(path)
        return 0

    if args.command == "rebalance":
        signals = pd.read_csv(data_dir / "signals.csv")
        prices = dict(zip(signals["symbol"], signals["price"], strict=False))
        current = {}
        if (data_dir / "positions.csv").exists():
            pos = pd.read_csv(data_dir / "positions.csv")
            current = dict(zip(pos["symbol"], pos["volume"], strict=False))
        targets, violations = generate_targets(
            signals,
            prices,
            current,
            equity=float(config.get("equity", 100_000)),
            config=PortfolioConfig(**config["portfolio"]),
        )
        if violations:
            for violation in violations:
                print(violation)
        planner = ExecutionPlanner(data_dir, live_enabled=bool(config.get("live_enabled", False)))
        orders = planner.plan_orders(targets, current, date.fromisoformat(_compact_date(args.date)), dry_run=args.dry_run)
        print(planner.export_orders(orders, date.fromisoformat(_compact_date(args.date))))
        return 0

    if args.command == "backtest":
        print("Backtest primitives are available through vnpy_pq.backtest.AShareBacktestEngine")
        return 0

    parser.error(f"Unsupported command: {args.command}")
    return 2


def _compact_date(value: str) -> str:
    if len(value) == 8 and value.isdigit():
        return f"{value[:4]}-{value[4:6]}-{value[6:]}"
    return value
