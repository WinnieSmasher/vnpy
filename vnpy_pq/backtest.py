from __future__ import annotations

from datetime import date

import pandas as pd

from .models import SimulatedFill


class AShareBacktestEngine:
    def __init__(
        self,
        commission_rate: float = 0.0003,
        min_commission: float = 5,
        stamp_tax_rate: float = 0.0005,
        slippage_bps: float = 5,
        participation_rate: float = 0.10,
        lot_size: int = 100,
    ) -> None:
        self.commission_rate = commission_rate
        self.min_commission = min_commission
        self.stamp_tax_rate = stamp_tax_rate
        self.slippage_bps = slippage_bps
        self.participation_rate = participation_rate
        self.lot_size = lot_size

    def simulate_order(
        self,
        bars: pd.DataFrame,
        symbol: str,
        trade_date: date,
        direction: str,
        requested_volume: int,
        requested_price: float,
        current_position: int,
        last_buy_date: date | None,
    ) -> SimulatedFill:
        direction = direction.upper()
        row = self._bar_for(bars, symbol, trade_date)
        empty = self._empty(symbol, trade_date, direction, requested_volume, "NO_BAR")
        if row is None:
            return empty

        volume = float(row.get("volume", 0) or 0)
        if volume <= 0:
            return self._empty(symbol, trade_date, direction, requested_volume, "SUSPENDED")

        limit_up = float(row.get("limit_up", 0) or 0)
        limit_down = float(row.get("limit_down", 0) or 0)
        high = float(row["high"])
        low = float(row["low"])
        if direction == "BUY" and limit_up and low >= limit_up:
            return self._empty(symbol, trade_date, direction, requested_volume, "LIMIT_UP")
        if direction == "SELL" and limit_down and high <= limit_down:
            return self._empty(symbol, trade_date, direction, requested_volume, "LIMIT_DOWN")

        if direction == "SELL" and last_buy_date == trade_date:
            return self._empty(symbol, trade_date, direction, requested_volume, "T1_BLOCKED")

        max_by_market = int((volume * self.participation_rate) // self.lot_size) * self.lot_size
        max_by_position = current_position if direction == "SELL" else requested_volume
        filled_volume = min(requested_volume, max_by_market, max_by_position)
        filled_volume = int(filled_volume // self.lot_size) * self.lot_size
        if filled_volume <= 0:
            return self._empty(symbol, trade_date, direction, requested_volume, "LOT_TOO_SMALL")

        slippage_ratio = self.slippage_bps / 10_000
        if direction == "BUY":
            price = requested_price * (1 + slippage_ratio)
        else:
            price = requested_price * (1 - slippage_ratio)
        turnover = price * filled_volume
        commission = max(turnover * self.commission_rate, self.min_commission)
        stamp_tax = turnover * self.stamp_tax_rate if direction == "SELL" else 0.0

        return SimulatedFill(
            symbol=symbol,
            trade_date=trade_date,
            direction=direction,
            requested_volume=requested_volume,
            filled_volume=filled_volume,
            price=price,
            commission=commission,
            stamp_tax=stamp_tax,
            slippage=abs(price - requested_price) * filled_volume,
        )

    def _bar_for(self, bars: pd.DataFrame, symbol: str, trade_date: date) -> pd.Series | None:
        frame = bars.copy()
        frame["date"] = pd.to_datetime(frame["date"]).dt.date
        matched = frame[(frame["symbol"] == symbol) & (frame["date"] == trade_date)]
        if matched.empty:
            return None
        return matched.iloc[0]

    def _empty(self, symbol: str, trade_date: date, direction: str, requested_volume: int, reason: str) -> SimulatedFill:
        return SimulatedFill(
            symbol=symbol,
            trade_date=trade_date,
            direction=direction,
            requested_volume=requested_volume,
            filled_volume=0,
            price=0,
            commission=0,
            stamp_tax=0,
            slippage=0,
            reason=reason,
        )
