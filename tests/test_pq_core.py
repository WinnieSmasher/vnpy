from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from vnpy_pq.backtest import AShareBacktestEngine
from vnpy_pq.cli import main
from vnpy_pq.config import load_config
from vnpy_pq.data import bar_dataframe_to_vnpy
from vnpy_pq.execution import ExecutionPlanner, LiveTradingDisabledError
from vnpy_pq.factors import FactorSpec, evaluate_factor_decay
from vnpy_pq.free_data import BaoStockDailyProvider, FreeDataPipeline
from vnpy_pq.portfolio import PortfolioConfig, generate_targets
from vnpy_pq.quality import check_bar_quality
from vnpy_pq.symbols import normalize_symbol


def test_symbol_normalization_and_bar_conversion() -> None:
    assert normalize_symbol("000001") == "000001.SZ"
    assert normalize_symbol("600000") == "600000.SH"
    assert normalize_symbol("000001.XSHE") == "000001.SZ"

    bars = pd.DataFrame(
        [
            {
                "date": "2024-01-02",
                "open": 10,
                "high": 11,
                "low": 9,
                "close": 10.5,
                "volume": 1000,
                "turnover": 10500,
            }
        ]
    )
    vnpy_bars = bar_dataframe_to_vnpy("000001.SZ", bars)

    assert vnpy_bars[0].symbol == "000001"
    assert vnpy_bars[0].exchange.value == "SZSE"
    assert vnpy_bars[0].close_price == 10.5


def test_quality_report_detects_common_a_share_data_problems() -> None:
    bars = pd.DataFrame(
        [
            {"date": "2024-01-02", "open": 10, "high": 11, "low": 9, "close": 10, "volume": 1000},
            {"date": "2024-01-02", "open": 10, "high": 11, "low": 9, "close": 10, "volume": 1000},
            {"date": "2024-01-04", "open": -1, "high": 9, "low": 10, "close": 40, "volume": 0},
        ]
    )

    report = check_bar_quality(
        "000001.SZ",
        bars,
        expected_dates=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
    )

    assert report.symbol == "000001.SZ"
    assert report.row_count == 3
    assert report.missing_dates == ["2024-01-03"]
    assert report.duplicate_dates == ["2024-01-02"]
    assert report.negative_price_rows == [2]
    assert report.ohlc_inconsistent_rows == [2]
    assert report.abnormal_return_rows == [2]
    assert report.zero_volume_rows == [2]
    assert not report.passed


def test_quality_report_allows_tiny_index_ohlc_rounding_noise() -> None:
    bars = pd.DataFrame(
        [
            {
                "date": "2024-01-02",
                "open": 2809.519,
                "high": 2823.749,
                "low": 2735.486,
                "close": 2735.485,
                "volume": 1000,
            }
        ]
    )

    report = check_bar_quality("399006.SZ", bars)

    assert report.ohlc_inconsistent_rows == []
    assert report.passed


def test_quality_report_empty_data_never_passes() -> None:
    bars = pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume", "turnover"])

    report = check_bar_quality("510300.SH", bars)

    assert report.row_count == 0
    assert not report.passed


def test_factor_decay_disables_unstable_public_factor_candidate() -> None:
    factors = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2024-01-01", "2024-01-02", "2024-01-02"]),
            "symbol": ["000001.SZ", "600000.SH", "000001.SZ", "600000.SH"],
            "crowded_factor": [1.0, 2.0, 2.0, 1.0],
        }
    )
    returns = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2024-01-01", "2024-01-02", "2024-01-02"]),
            "symbol": ["000001.SZ", "600000.SH", "000001.SZ", "600000.SH"],
            "forward_return": [-0.01, 0.01, -0.02, 0.02],
        }
    )

    evaluation = evaluate_factor_decay(
        factors,
        returns,
        FactorSpec(name="crowded_factor", min_abs_ic=0.05, max_turnover=0.8, enabled=True),
    )

    assert evaluation.name == "crowded_factor"
    assert evaluation.disabled_reason
    assert not evaluation.enabled


def test_portfolio_respects_small_account_low_frequency_limits() -> None:
    signals = pd.DataFrame(
        {
            "symbol": [f"{i:06d}.SZ" for i in range(1, 31)],
            "score": list(range(30, 0, -1)),
            "enabled": [True] * 10 + [False] * 20,
        }
    )
    prices = {symbol: 10.0 for symbol in signals["symbol"]}
    current = {"000001.SZ": 1000}

    targets, violations = generate_targets(
        signals,
        prices,
        current_positions=current,
        equity=100_000,
        config=PortfolioConfig(max_positions=20, max_weight=0.08, cash_reserve=0.10, lot_size=100),
    )

    assert len(targets) == 10
    assert all(t.weight <= 0.08 for t in targets)
    assert all(t.volume % 100 == 0 for t in targets)
    assert all(t.symbol in set(signals.loc[signals["enabled"], "symbol"]) for t in targets)
    assert violations == []


def test_execution_planner_exports_dry_run_orders_and_blocks_live_trading(tmp_path: Path) -> None:
    planner = ExecutionPlanner(output_dir=tmp_path, live_enabled=False)
    targets = [
        {"symbol": "000001.SZ", "target_volume": 1000, "target_price": 10.0},
        {"symbol": "600000.SH", "target_volume": 0, "target_price": 12.0},
    ]
    current = {"000001.SZ": 700, "600000.SH": 500}

    orders = planner.plan_orders(targets, current, trade_date=date(2024, 1, 5), dry_run=True)
    output_file = planner.export_orders(orders, trade_date=date(2024, 1, 5))

    assert [order.direction for order in orders] == ["BUY", "SELL"]
    assert output_file.exists()
    assert "000001.SZ" in output_file.read_text(encoding="utf-8")
    with pytest.raises(LiveTradingDisabledError):
        planner.send_live_orders(orders)


def test_config_loader_accepts_windows_utf8_bom(tmp_path: Path) -> None:
    config_path = tmp_path / "pq_setting.json"
    config_path.write_text('{"data_dir":"D:/tmp/pq","equity":50000}', encoding="utf-8-sig")

    config = load_config(config_path)

    assert config["data_dir"] == "D:/tmp/pq"
    assert config["equity"] == 50000


def test_baostock_provider_maps_symbols_and_standardizes_rows() -> None:
    assert BaoStockDailyProvider.to_baostock_code("600000.SH") == "sh.600000"
    assert BaoStockDailyProvider.to_baostock_code("000001.SZ") == "sz.000001"

    raw = pd.DataFrame(
        [
            {
                "date": "2024-01-02",
                "code": "sz.000001",
                "open": "10.0",
                "high": "10.5",
                "low": "9.8",
                "close": "10.2",
                "preclose": "9.9",
                "volume": "100000",
                "amount": "1020000",
                "turn": "0.8",
                "tradestatus": "1",
                "pctChg": "3.03",
                "isST": "0",
            }
        ]
    )

    standardized = BaoStockDailyProvider.standardize_history(raw)

    assert list(standardized.columns) == [
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "turnover",
        "pre_close",
        "turnover_rate",
        "trade_status",
        "pct_chg",
        "is_st",
    ]
    assert standardized.loc[0, "turnover"] == 1020000
    assert standardized.loc[0, "is_st"] == 0


class FakeFreeProvider:
    source_name = "fake"

    def list_symbols(self, trade_date: str | None = None, limit: int | None = None) -> list[str]:
        symbols = ["000001.SZ", "600000.SH"]
        return symbols[:limit] if limit else symbols

    def fetch_daily(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "date": "2024-01-02",
                    "open": 10,
                    "high": 10.5,
                    "low": 9.9,
                    "close": 10.2,
                    "volume": 1000,
                    "turnover": 10200,
                },
                {
                    "date": "2024-01-03",
                    "open": 10.2,
                    "high": 10.4,
                    "low": 10.0,
                    "close": 10.1,
                    "volume": 900,
                    "turnover": 9090,
                },
            ]
        )


def test_free_data_pipeline_keeps_raw_normalized_and_quality_outputs(tmp_path: Path) -> None:
    pipeline = FreeDataPipeline(tmp_path, provider=FakeFreeProvider())

    result = pipeline.bootstrap(
        start="20240102",
        end="20240103",
        limit=1,
        expected_dates=pd.to_datetime(["2024-01-02", "2024-01-03"]),
    )

    assert result.symbols == ["000001.SZ"]
    assert (tmp_path / "raw" / "fake" / "000001_SZ.csv").exists()
    assert (tmp_path / "normalized" / "bars" / "000001.SZ.parquet").exists()
    assert (tmp_path / "reports" / "quality_000001_SZ.json").exists()
    assert result.quality_reports[0].passed


def test_free_data_pipeline_preserves_low_frequency_risk_columns(tmp_path: Path) -> None:
    class RichFakeProvider(FakeFreeProvider):
        def fetch_daily(self, symbol: str, start: str, end: str) -> pd.DataFrame:
            frame = super().fetch_daily(symbol, start, end)
            frame["pre_close"] = [9.9, 10.2]
            frame["turnover_rate"] = [0.8, 0.7]
            frame["trade_status"] = [1, 1]
            frame["pct_chg"] = [3.03, -0.98]
            frame["is_st"] = [0, 0]
            return frame

    pipeline = FreeDataPipeline(tmp_path, provider=RichFakeProvider())

    pipeline.bootstrap(start="20240102", end="20240103", limit=1)
    normalized = pd.read_parquet(tmp_path / "normalized" / "bars" / "000001.SZ.parquet")

    assert {"pre_close", "turnover_rate", "trade_status", "pct_chg", "is_st"}.issubset(normalized.columns)


def test_free_data_pipeline_uses_provider_calendar_for_missing_days(tmp_path: Path) -> None:
    class CalendarFakeProvider(FakeFreeProvider):
        def fetch_daily(self, symbol: str, start: str, end: str) -> pd.DataFrame:
            return pd.DataFrame(
                [
                    {
                        "date": "2024-01-02",
                        "open": 10,
                        "high": 10.5,
                        "low": 9.9,
                        "close": 10.2,
                        "volume": 1000,
                        "turnover": 10200,
                    },
                    {
                        "date": "2024-01-04",
                        "open": 10.1,
                        "high": 10.4,
                        "low": 10.0,
                        "close": 10.3,
                        "volume": 900,
                        "turnover": 9270,
                    },
                ]
            )

        def list_trade_dates(self, start: str, end: str) -> list[pd.Timestamp]:
            return list(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]))

    pipeline = FreeDataPipeline(tmp_path, provider=CalendarFakeProvider())

    result = pipeline.bootstrap(start="20240102", end="20240104", limit=1)

    assert result.quality_reports[0].missing_dates == ["2024-01-03"]


def test_doctor_reports_free_data_dependencies(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["doctor"]) == 0

    output = capsys.readouterr().out

    assert "baostock" in output
    assert "akshare" in output
    assert "tushare" in output


def test_backtest_model_applies_t1_lot_limit_suspend_costs_and_slippage() -> None:
    engine = AShareBacktestEngine(
        commission_rate=0.0003,
        min_commission=5,
        stamp_tax_rate=0.0005,
        slippage_bps=5,
        participation_rate=0.1,
    )
    bars = pd.DataFrame(
        [
            {
                "date": "2024-01-02",
                "symbol": "000001.SZ",
                "open": 10,
                "high": 10.2,
                "low": 9.8,
                "close": 10,
                "pre_close": 9.9,
                "volume": 1000,
                "limit_up": 10.89,
                "limit_down": 8.91,
            },
            {
                "date": "2024-01-03",
                "symbol": "000001.SZ",
                "open": 11,
                "high": 11,
                "low": 11,
                "close": 11,
                "pre_close": 10,
                "volume": 0,
                "limit_up": 11,
                "limit_down": 9,
            },
            {
                "date": "2024-01-04",
                "symbol": "000001.SZ",
                "open": 10.5,
                "high": 10.7,
                "low": 10.2,
                "close": 10.4,
                "pre_close": 11,
                "volume": 2000,
                "limit_up": 12.1,
                "limit_down": 9.9,
            },
        ]
    )

    buy = engine.simulate_order(
        bars,
        symbol="000001.SZ",
        trade_date=date(2024, 1, 2),
        direction="BUY",
        requested_volume=156,
        requested_price=10,
        current_position=0,
        last_buy_date=None,
    )
    same_day_sell = engine.simulate_order(
        bars,
        symbol="000001.SZ",
        trade_date=date(2024, 1, 2),
        direction="SELL",
        requested_volume=100,
        requested_price=10,
        current_position=100,
        last_buy_date=date(2024, 1, 2),
    )
    suspended_buy = engine.simulate_order(
        bars,
        symbol="000001.SZ",
        trade_date=date(2024, 1, 3),
        direction="BUY",
        requested_volume=100,
        requested_price=11,
        current_position=0,
        last_buy_date=None,
    )
    later_sell = engine.simulate_order(
        bars,
        symbol="000001.SZ",
        trade_date=date(2024, 1, 4),
        direction="SELL",
        requested_volume=1000,
        requested_price=10.4,
        current_position=100,
        last_buy_date=date(2024, 1, 2),
    )

    assert buy.filled_volume == 100
    assert buy.price > 10
    assert buy.commission == 5
    assert not same_day_sell.filled
    assert same_day_sell.reason == "T1_BLOCKED"
    assert not suspended_buy.filled
    assert suspended_buy.reason == "SUSPENDED"
    assert later_sell.filled_volume == 100
    assert later_sell.stamp_tax > 0
