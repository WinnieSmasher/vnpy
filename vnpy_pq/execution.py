from __future__ import annotations

from collections.abc import Iterable
import csv
from dataclasses import asdict
from datetime import date
from pathlib import Path

from .models import ExecutionOrder, TargetPosition


class LiveTradingDisabledError(RuntimeError):
    pass


class ExecutionPlanner:
    def __init__(self, output_dir: str | Path, live_enabled: bool = False) -> None:
        self.output_dir = Path(output_dir)
        self.order_dir = self.output_dir / "orders"
        self.order_dir.mkdir(parents=True, exist_ok=True)
        self.live_enabled = live_enabled

    def plan_orders(
        self,
        targets: Iterable[TargetPosition | dict],
        current_positions: dict[str, int],
        trade_date: date,
        dry_run: bool = True,
    ) -> list[ExecutionOrder]:
        orders: list[ExecutionOrder] = []
        for item in targets:
            if isinstance(item, TargetPosition):
                symbol = item.symbol
                target_volume = item.volume
                price = item.target_price
            else:
                symbol = str(item["symbol"])
                target_volume = int(item["target_volume"])
                price = float(item["target_price"])

            current_volume = int(current_positions.get(symbol, 0))
            diff = target_volume - current_volume
            if diff == 0:
                continue
            orders.append(
                ExecutionOrder(
                    trade_date=trade_date,
                    symbol=symbol,
                    direction="BUY" if diff > 0 else "SELL",
                    volume=abs(diff),
                    price=price,
                    dry_run=dry_run,
                )
            )
        return orders

    def export_orders(self, orders: Iterable[ExecutionOrder], trade_date: date) -> Path:
        path = self.order_dir / f"orders_{trade_date:%Y%m%d}.csv"
        rows = [asdict(order) for order in orders]
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["trade_date", "symbol", "direction", "volume", "price", "dry_run"],
            )
            writer.writeheader()
            writer.writerows(rows)
        return path

    def send_live_orders(self, orders: Iterable[ExecutionOrder]) -> None:
        if not self.live_enabled:
            raise LiveTradingDisabledError("live_enabled=false; refusing to send real broker orders")
        raise NotImplementedError("Broker gateway binding must be provided explicitly before live trading")
