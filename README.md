# Personal A-Share Low-Frequency Quant Middleware

This repository is a personal fork of [vn.py / VeighNa](https://github.com/vnpy/vnpy), extended with a small, conservative middleware layer for China A-share low-frequency research and dry-run trading workflows.

The goal is not to ship a magic strategy. The goal is to make a small-account, low-frequency quant workflow less fragile by putting data capture, cleaning, quality checks, factor decay review, portfolio constraints, A-share trading rules, and dry-run execution in one reproducible place.

## Current Status

The project currently contains:

- `vnpy_pq`: personal quant middleware package.
- Free data bootstrap through BaoStock.
- Local raw, normalized, and research-clean data layers.
- Data quality reports for missing dates, duplicate dates, bad OHLC, zero-volume days, abnormal returns, and empty datasets.
- Basic factor evaluation utilities for IC decay and turnover checks.
- Conservative portfolio target generation for small accounts.
- A-share backtest primitives covering lot size, T+1, suspended trading, daily price limits, commission, stamp tax, volume participation, and slippage.
- Dry-run execution planner that exports CSV orders and refuses real broker orders unless explicitly enabled.

Local sample data has been downloaded and cleaned under:

```text
D:\vnpy\.pqdata
```

This data directory is intentionally ignored by Git. The cloud repository contains code, tests, and configuration only.

## Design Principles

- Free data is treated as untrusted but useful.
- Raw data is preserved before normalization.
- Research uses cleaned snapshots, not live ad-hoc downloads.
- Trading simulation uses real unadjusted prices for execution constraints.
- Return/factor research should use a separate adjusted-price layer.
- Public factors are candidates for human review, not automatic money-making rules.
- The system defaults to dry-run mode and must not place live orders by accident.

## Data Layout

```text
.pqdata/
  raw/baostock/                 # Original CSV downloads
  normalized/bars/              # Standardized parquet bars
  research_clean/bars/          # Cleaned research inputs
  reports/                      # Quality and cleaning summaries
```

The current expanded local dataset includes:

- 7 market index series from 2015-01-05 to 2024-12-31.
- 30 large-cap/high-liquidity stock samples across finance, consumer, manufacturing, pharma, power, technology, and new energy.
- A cleaning summary at `.pqdata/reports/research_clean_summary_20150101_20241231.csv`.

ETF data is not pulled from BaoStock because BaoStock returned empty rows for common ETF symbols such as `510300.SH` and `159915.SZ`. ETF support should be added through AkShare or QMT/xtdata later.

## Quick Start

Install the free data dependency:

```powershell
cd D:\vnpy
python -m pip install baostock
```

Check local capabilities:

```powershell
python -m vnpy_pq doctor
```

Download a small free-data sample:

```powershell
python -m vnpy_pq bootstrap-free --start 20240101 --end 20241231 --symbols 000001.SZ,600000.SH --config pq_setting.example.json
```

Download a larger but still conservative sample:

```powershell
python -m vnpy_pq bootstrap-free --start 20150101 --end 20241231 --limit 30 --config pq_setting.example.json
```

Run the tests in PowerShell:

```powershell
$files = @(Get-ChildItem -LiteralPath tests -Filter 'test_pq_*.py' | ForEach-Object { $_.FullName })
python -m pytest $files
```

Run lint checks:

```powershell
python -m ruff check vnpy_pq tests/test_pq_core.py
```

## How The Data Should Be Used

Index data is for regime context and benchmark comparison. It helps answer questions like whether large caps, mid caps, small caps, or growth stocks are leading, and whether market risk is elevated. It should not directly become an automatic trading signal.

Stock sample data is for validating the pipeline. It helps test cleaning, suspended-day filtering, turnover constraints, execution assumptions, and portfolio rules. It is not a recommended stock list.

The `research_clean` layer is the first layer suitable for research. It filters zero-volume rows, obvious OHLC errors, ST rows where available, and non-trading rows. Raw and normalized data remain available for audit.

Core alpha ideas and money-making strategy logic are intentionally left for human reasoning. Code can calculate, test, and enforce discipline; it should not invent the investment thesis.

## Safety Defaults

The system defaults to:

- no high-frequency trading;
- no tick or Level 2 dependency;
- no GUI automation;
- no live broker orders;
- no automatic use of public GitHub factors as production signals;
- no pushing local `.pqdata` data files into GitHub.

Real broker execution should only be connected after explicit manual review, account confirmation, and `live_enabled=true`.

## Important Files

- `vnpy_pq/free_data.py`: BaoStock free-data bootstrap and raw/clean data pipeline.
- `vnpy_pq/quality.py`: data quality checks.
- `vnpy_pq/factors.py`: factor decay and turnover evaluation helpers.
- `vnpy_pq/portfolio.py`: conservative target-position generator.
- `vnpy_pq/backtest.py`: A-share execution-rule simulation primitives.
- `vnpy_pq/execution.py`: dry-run order planner.
- `pq_setting.example.json`: default low-cost personal setup.
- `tests/test_pq_core.py`: behavior tests for the middleware.

## Contributors

- WinnieSmasher: project owner and human strategy lead.
- Codex: AI coding collaborator for the `vnpy_pq` middleware, data pipeline, tests, and documentation.
- vn.py / VeighNa contributors: upstream framework authors and maintainers.

GitHub's automatic Contributors panel is generated from commit metadata. This README records Codex's role as an AI collaborator, but GitHub may not show Codex as a clickable contributor account unless GitHub recognizes the commit author or co-author email.

## Upstream Attribution

This project is built on top of the open-source vn.py / VeighNa framework.

- Upstream repository: <https://github.com/vnpy/vnpy>
- Upstream documentation: <https://www.vnpy.com/docs>
- License: MIT, inherited from upstream unless stated otherwise.

This fork is a personal research and engineering environment. It is not financial advice and does not promise investment returns.
