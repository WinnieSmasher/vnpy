from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from pathlib import Path

import pandas as pd

from .data import LocalBarStore, standardize_bar_dataframe
from .models import DataQualityReport
from .quality import check_bar_quality, save_quality_report
from .symbols import normalize_symbol, split_symbol


@dataclass(slots=True)
class FreeDataResult:
    symbols: list[str]
    raw_paths: list[Path]
    normalized_paths: list[Path]
    report_paths: list[Path]
    quality_reports: list[DataQualityReport]


class BaoStockDailyProvider:
    source_name = "baostock"

    def __init__(self, adjustflag: str = "3") -> None:
        self.adjustflag = adjustflag
        self._bs = None
        self._logged_in = False

    @staticmethod
    def to_baostock_code(symbol: str) -> str:
        code, market = split_symbol(symbol)
        prefix = "sh" if market == "SH" else "sz"
        return f"{prefix}.{code}"

    @staticmethod
    def from_baostock_code(code: str) -> str:
        market, stock_code = code.lower().split(".", 1)
        if market == "sh":
            return normalize_symbol(f"{stock_code}.SH")
        if market == "sz":
            return normalize_symbol(f"{stock_code}.SZ")
        raise ValueError(f"Unsupported baostock code: {code}")

    @staticmethod
    def standardize_history(raw: pd.DataFrame) -> pd.DataFrame:
        rename = {
            "amount": "turnover",
            "preclose": "pre_close",
            "turn": "turnover_rate",
            "tradestatus": "trade_status",
            "pctChg": "pct_chg",
            "isST": "is_st",
        }
        df = raw.rename(columns=rename).copy()
        keep = [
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
        for col in keep:
            if col not in df.columns:
                df[col] = 0
        df = df[keep]
        df["date"] = pd.to_datetime(df["date"])
        for col in keep[1:]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        return df.sort_values("date").reset_index(drop=True)

    def list_symbols(self, trade_date: str | None = None, limit: int | None = None) -> list[str]:
        bs = self._ensure_login()
        query = bs.query_all_stock(day=_to_baostock_date(trade_date) if trade_date else None)
        rows: list[list[str]] = []
        while query.error_code == "0" and query.next():
            rows.append(query.get_row_data())
        if query.error_code != "0":
            raise RuntimeError(f"baostock query_all_stock failed: {query.error_msg}")
        frame = pd.DataFrame(rows, columns=query.fields)
        if frame.empty:
            return []

        symbols: list[str] = []
        for code in frame["code"]:
            if _is_supported_a_share_code(code):
                symbols.append(self.from_baostock_code(code))
        symbols = sorted(set(symbols))
        return symbols[:limit] if limit else symbols

    def list_trade_dates(self, start: str, end: str) -> list[pd.Timestamp]:
        bs = self._ensure_login()
        query = bs.query_trade_dates(
            start_date=_to_baostock_date(start),
            end_date=_to_baostock_date(end),
        )
        rows: list[list[str]] = []
        while query.error_code == "0" and query.next():
            rows.append(query.get_row_data())
        if query.error_code != "0":
            raise RuntimeError(f"baostock query_trade_dates failed: {query.error_msg}")
        frame = pd.DataFrame(rows, columns=query.fields)
        if frame.empty:
            return []
        open_days = frame[frame["is_trading_day"].astype(str) == "1"]["calendar_date"]
        return list(pd.to_datetime(open_days))

    def fetch_daily(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        bs = self._ensure_login()
        query = bs.query_history_k_data_plus(
            self.to_baostock_code(symbol),
            "date,code,open,high,low,close,preclose,volume,amount,turn,tradestatus,pctChg,isST",
            start_date=_to_baostock_date(start),
            end_date=_to_baostock_date(end),
            frequency="d",
            adjustflag=self.adjustflag,
        )
        rows: list[list[str]] = []
        while query.error_code == "0" and query.next():
            rows.append(query.get_row_data())
        if query.error_code != "0":
            raise RuntimeError(f"baostock query_history_k_data_plus failed: {query.error_msg}")
        raw = pd.DataFrame(rows, columns=query.fields)
        return self.standardize_history(raw)

    def close(self) -> None:
        if self._bs is not None and self._logged_in:
            self._bs.logout()
            self._logged_in = False

    def _ensure_login(self):
        if self._bs is None:
            self._bs = import_module("baostock")
        if not self._logged_in:
            result = self._bs.login()
            if result.error_code != "0":
                raise RuntimeError(f"baostock login failed: {result.error_msg}")
            self._logged_in = True
        return self._bs


class FreeDataPipeline:
    def __init__(self, output_dir: str | Path, provider: object | None = None) -> None:
        self.output_dir = Path(output_dir)
        self.provider = provider or BaoStockDailyProvider()
        self.raw_dir = self.output_dir / "raw" / self.provider.source_name
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.normalized_store = LocalBarStore(self.output_dir / "normalized")

    def bootstrap(
        self,
        start: str,
        end: str,
        symbols: list[str] | None = None,
        limit: int | None = None,
        expected_dates: pd.Series | pd.DatetimeIndex | list | None = None,
    ) -> FreeDataResult:
        selected = symbols or self.provider.list_symbols(trade_date=end, limit=limit)
        selected = [normalize_symbol(symbol) for symbol in selected]
        if limit and symbols:
            selected = selected[:limit]

        provider_calendar = expected_dates
        if provider_calendar is None:
            list_trade_dates = getattr(self.provider, "list_trade_dates", None)
            if callable(list_trade_dates):
                provider_calendar = list_trade_dates(start, end)

        raw_paths: list[Path] = []
        normalized_paths: list[Path] = []
        report_paths: list[Path] = []
        reports: list[DataQualityReport] = []

        for symbol in selected:
            data = self.provider.fetch_daily(symbol, start, end)
            raw_path = self._save_raw(symbol, data)
            normalized = standardize_bar_dataframe(data)
            normalized_path = self.normalized_store.save(symbol, normalized)
            symbol_expected_dates = _expected_dates_for_symbol(normalized, provider_calendar)
            report = check_bar_quality(symbol, normalized, expected_dates=symbol_expected_dates)
            report_path = save_quality_report(report, self.output_dir, f"quality_{symbol.replace('.', '_')}")

            raw_paths.append(raw_path)
            normalized_paths.append(normalized_path)
            report_paths.append(report_path)
            reports.append(report)

        close = getattr(self.provider, "close", None)
        if callable(close):
            close()

        return FreeDataResult(
            symbols=selected,
            raw_paths=raw_paths,
            normalized_paths=normalized_paths,
            report_paths=report_paths,
            quality_reports=reports,
        )

    def _save_raw(self, symbol: str, data: pd.DataFrame) -> Path:
        path = self.raw_dir / f"{symbol.replace('.', '_')}.csv"
        data.to_csv(path, index=False, encoding="utf-8")
        return path


def _to_baostock_date(value: str | None) -> str:
    if not value:
        return ""
    if len(value) == 8 and value.isdigit():
        return f"{value[:4]}-{value[4:6]}-{value[6:]}"
    return value


def _is_supported_a_share_code(code: str) -> bool:
    lowered = code.lower()
    return lowered.startswith(("sh.60", "sz.00", "sz.30"))


def _expected_dates_for_symbol(
    data: pd.DataFrame,
    expected_dates: pd.Series | pd.DatetimeIndex | list | None,
) -> pd.DatetimeIndex | None:
    if expected_dates is None or data.empty:
        return None

    calendar = pd.DatetimeIndex(pd.to_datetime(expected_dates).normalize())
    dates = pd.to_datetime(data["date"]).dt.normalize()
    start = dates.min()
    end = dates.max()
    return calendar[(calendar >= start) & (calendar <= end)]
