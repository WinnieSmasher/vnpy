from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(slots=True)
class DataQualityReport:
    symbol: str
    row_count: int
    missing_dates: list[str] = field(default_factory=list)
    duplicate_dates: list[str] = field(default_factory=list)
    negative_price_rows: list[int] = field(default_factory=list)
    ohlc_inconsistent_rows: list[int] = field(default_factory=list)
    abnormal_return_rows: list[int] = field(default_factory=list)
    zero_volume_rows: list[int] = field(default_factory=list)
    adjustment_anomaly_rows: list[int] = field(default_factory=list)
    cross_source_differences: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        if self.row_count <= 0:
            return False
        return not any(
            [
                self.missing_dates,
                self.duplicate_dates,
                self.negative_price_rows,
                self.ohlc_inconsistent_rows,
                self.abnormal_return_rows,
                self.zero_volume_rows,
                self.adjustment_anomaly_rows,
                self.cross_source_differences,
            ]
        )


@dataclass(slots=True)
class FactorSpec:
    name: str
    min_abs_ic: float = 0.02
    max_turnover: float = 0.6
    enabled: bool = True


@dataclass(slots=True)
class FactorEvaluation:
    name: str
    mean_ic: float
    abs_mean_ic: float
    turnover: float
    monthly_stability: float
    enabled: bool
    disabled_reason: str = ""


@dataclass(slots=True)
class TargetPosition:
    symbol: str
    weight: float
    volume: int
    target_price: float


@dataclass(slots=True)
class ExecutionOrder:
    trade_date: date
    symbol: str
    direction: str
    volume: int
    price: float
    dry_run: bool = True


@dataclass(slots=True)
class RiskViolation:
    code: str
    message: str
    symbol: str = ""


@dataclass(slots=True)
class SimulatedFill:
    symbol: str
    trade_date: date
    direction: str
    requested_volume: int
    filled_volume: int
    price: float
    commission: float
    stamp_tax: float
    slippage: float
    reason: str = ""

    @property
    def filled(self) -> bool:
        return self.filled_volume > 0
