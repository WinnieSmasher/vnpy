from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import json

import pandas as pd

from .data import standardize_bar_dataframe
from .models import DataQualityReport
from .symbols import normalize_symbol


def _date_strings(values: pd.Series | pd.Index) -> list[str]:
    dates = pd.to_datetime(values)
    return [str(item.date()) for item in dates]


def check_bar_quality(
    symbol: str,
    bars: pd.DataFrame,
    expected_dates: pd.Series | pd.DatetimeIndex | list | None = None,
    abnormal_return_threshold: float = 0.2,
    adjustment_return_threshold: float = 0.35,
    ohlc_relative_tolerance: float = 0.0001,
) -> DataQualityReport:
    df = standardize_bar_dataframe(bars)
    normalized = normalize_symbol(symbol)

    duplicate_dates = _date_strings(df.loc[df["date"].duplicated(keep=False), "date"].drop_duplicates())

    missing_dates: list[str] = []
    if expected_dates is not None:
        expected = pd.DatetimeIndex(pd.to_datetime(expected_dates).normalize())
        actual = pd.DatetimeIndex(df["date"].dt.normalize().drop_duplicates())
        missing_dates = _date_strings(expected.difference(actual))

    price_cols = ["open", "high", "low", "close"]
    negative_price_rows = df.index[(df[price_cols] < 0).any(axis=1)].tolist()
    tolerance = df[price_cols].abs().max(axis=1).fillna(0) * ohlc_relative_tolerance
    ohlc_mask = (
        (df["high"] < df["low"] - tolerance)
        | (df["open"] > df["high"] + tolerance)
        | (df["open"] < df["low"] - tolerance)
        | (df["close"] > df["high"] + tolerance)
        | (df["close"] < df["low"] - tolerance)
    )
    ohlc_inconsistent_rows = df.index[ohlc_mask].tolist()

    returns = df["close"].pct_change(fill_method=None).abs()
    abnormal_return_rows = df.index[returns > abnormal_return_threshold].tolist()
    zero_volume_rows = df.index[df["volume"].fillna(0) <= 0].tolist()

    adjustment_anomaly_rows: list[int] = []
    if "adj_factor" in bars.columns:
        adj = pd.to_numeric(bars["adj_factor"], errors="coerce")
        adj_returns = adj.pct_change(fill_method=None).abs()
        adjustment_anomaly_rows = bars.index[adj_returns > adjustment_return_threshold].tolist()

    return DataQualityReport(
        symbol=normalized,
        row_count=len(df),
        missing_dates=missing_dates,
        duplicate_dates=duplicate_dates,
        negative_price_rows=negative_price_rows,
        ohlc_inconsistent_rows=ohlc_inconsistent_rows,
        abnormal_return_rows=abnormal_return_rows,
        zero_volume_rows=zero_volume_rows,
        adjustment_anomaly_rows=adjustment_anomaly_rows,
    )


def save_quality_report(report: DataQualityReport, output_dir: str | Path, name: str) -> Path:
    report_dir = Path(output_dir) / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    path = report_dir / f"{name}.json"
    path.write_text(json.dumps(asdict(report), ensure_ascii=False, indent=2), encoding="utf-8")
    return path
