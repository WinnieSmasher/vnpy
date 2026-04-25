from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .models import RiskViolation, TargetPosition
from .symbols import normalize_symbol


@dataclass(slots=True)
class PortfolioConfig:
    max_positions: int = 20
    max_weight: float = 0.08
    cash_reserve: float = 0.10
    min_holding_days: int = 5
    max_daily_turnover: float = 0.20
    lot_size: int = 100


def _round_lot(volume: float, lot_size: int) -> int:
    return max(0, int(volume // lot_size) * lot_size)


def generate_targets(
    signals: pd.DataFrame,
    prices: dict[str, float],
    current_positions: dict[str, int],
    equity: float,
    config: PortfolioConfig | None = None,
) -> tuple[list[TargetPosition], list[RiskViolation]]:
    config = config or PortfolioConfig()
    frame = signals.copy()
    if "enabled" in frame.columns:
        frame = frame[frame["enabled"]]
    frame["symbol"] = frame["symbol"].map(normalize_symbol)
    frame = frame.sort_values("score", ascending=False).head(config.max_positions)

    if frame.empty:
        return [], []

    investable = equity * (1 - config.cash_reserve)
    weight = min(config.max_weight, (1 - config.cash_reserve) / len(frame))
    targets: list[TargetPosition] = []
    violations: list[RiskViolation] = []

    for row in frame.itertuples(index=False):
        symbol = row.symbol
        price = float(prices.get(symbol, 0))
        if price <= 0:
            violations.append(RiskViolation("MISSING_PRICE", "Missing or non-positive target price", symbol))
            continue

        target_value = min(investable * weight / ((1 - config.cash_reserve) or 1), equity * config.max_weight)
        volume = _round_lot(target_value / price, config.lot_size)
        if volume <= 0:
            violations.append(RiskViolation("LOT_TOO_SMALL", "Target value is below one lot", symbol))
            continue
        targets.append(TargetPosition(symbol=symbol, weight=weight, volume=volume, target_price=price))

    return targets, violations
