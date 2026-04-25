from __future__ import annotations

from collections.abc import Iterable
from importlib import import_module
from pathlib import Path

import pandas as pd

from vnpy.trader.constant import Interval
from vnpy.trader.object import BarData

from .symbols import normalize_symbol, split_symbol, to_akshare_symbol, to_vnpy_exchange


BAR_COLUMNS: list[str] = ["date", "open", "high", "low", "close", "volume", "turnover"]
OPTIONAL_BAR_COLUMNS: list[str] = [
    "pre_close",
    "turnover_rate",
    "trade_status",
    "pct_chg",
    "is_st",
]


def standardize_bar_dataframe(data: pd.DataFrame) -> pd.DataFrame:
    df = data.copy()
    rename = {
        "日期": "date",
        "开盘": "open",
        "最高": "high",
        "最低": "low",
        "收盘": "close",
        "成交量": "volume",
        "成交额": "turnover",
    }
    df = df.rename(columns=rename)
    if "turnover" not in df.columns:
        df["turnover"] = 0
    missing = [col for col in BAR_COLUMNS if col not in df.columns]
    if missing:
        raise ValueError(f"Missing bar columns: {missing}")
    columns = BAR_COLUMNS + [col for col in OPTIONAL_BAR_COLUMNS if col in df.columns]
    df = df[columns].copy()
    df["date"] = pd.to_datetime(df["date"])
    for col in [col for col in columns if col != "date"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.sort_values("date").reset_index(drop=True)


def bar_dataframe_to_vnpy(symbol: str, data: pd.DataFrame) -> list[BarData]:
    normalized = normalize_symbol(symbol)
    code, _ = split_symbol(normalized)
    exchange = to_vnpy_exchange(normalized)
    df = standardize_bar_dataframe(data)

    bars: list[BarData] = []
    for row in df.itertuples(index=False):
        dt = row.date.to_pydatetime() if hasattr(row.date, "to_pydatetime") else row.date
        bars.append(
            BarData(
                symbol=code,
                exchange=exchange,
                datetime=dt,
                interval=Interval.DAILY,
                open_price=float(row.open),
                high_price=float(row.high),
                low_price=float(row.low),
                close_price=float(row.close),
                volume=float(row.volume),
                turnover=float(row.turnover),
                gateway_name="PQ",
            )
        )
    return bars


class LocalBarStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.bar_dir = self.root / "bars"
        self.bar_dir.mkdir(parents=True, exist_ok=True)

    def path_for(self, symbol: str) -> Path:
        return self.bar_dir / f"{normalize_symbol(symbol)}.parquet"

    def save(self, symbol: str, data: pd.DataFrame) -> Path:
        path = self.path_for(symbol)
        df = standardize_bar_dataframe(data)
        if path.exists():
            old = pd.read_parquet(path)
            df = pd.concat([old, df], ignore_index=True)
            df = df.drop_duplicates(subset=["date"], keep="last")
            df = df.sort_values("date").reset_index(drop=True)
        df.to_parquet(path, index=False)
        return path

    def load(self, symbol: str) -> pd.DataFrame:
        return pd.read_parquet(self.path_for(symbol))


class AkShareDailyProvider:
    def __init__(self, adjust: str = "qfq") -> None:
        self.adjust = adjust

    def fetch_daily(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        akshare = import_module("akshare")
        raw = akshare.stock_zh_a_hist(
            symbol=to_akshare_symbol(symbol),
            period="daily",
            start_date=start,
            end_date=end,
            adjust=self.adjust,
        )
        return standardize_bar_dataframe(raw)


class TushareDailyProvider:
    def __init__(self, token: str) -> None:
        self.token = token

    def fetch_daily(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        tushare = import_module("tushare")
        pro = tushare.pro_api(self.token)
        code, market = split_symbol(symbol)
        ts_code = f"{code}.{market}"
        raw = pro.daily(ts_code=ts_code, start_date=start, end_date=end)
        raw = raw.rename(
            columns={
                "trade_date": "date",
                "vol": "volume",
                "amount": "turnover",
            }
        )
        raw["date"] = pd.to_datetime(raw["date"], format="%Y%m%d")
        return standardize_bar_dataframe(raw)


def download_bars(
    symbols: Iterable[str],
    start: str,
    end: str,
    output_dir: str | Path,
    provider: object | None = None,
) -> list[Path]:
    store = LocalBarStore(output_dir)
    provider = provider or AkShareDailyProvider()
    paths: list[Path] = []
    for symbol in symbols:
        data = provider.fetch_daily(symbol, start, end)  # type: ignore[attr-defined]
        paths.append(store.save(symbol, data))
    return paths
