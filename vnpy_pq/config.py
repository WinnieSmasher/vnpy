from __future__ import annotations

import json
from pathlib import Path
from typing import Any


DEFAULT_CONFIG: dict[str, Any] = {
    "data_dir": "D:/vnpy/.pqdata",
    "commission_rate": 0.0003,
    "min_commission": 5,
    "stamp_tax_rate": 0.0005,
    "slippage_bps": 5,
    "participation_rate": 0.10,
    "portfolio": {
        "max_positions": 20,
        "max_weight": 0.08,
        "cash_reserve": 0.10,
        "min_holding_days": 5,
        "max_daily_turnover": 0.20,
        "lot_size": 100,
    },
    "live_enabled": False,
}


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    config = DEFAULT_CONFIG.copy()
    config["portfolio"] = DEFAULT_CONFIG["portfolio"].copy()
    if not path:
        return config
    loaded = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    for key, value in loaded.items():
        if key == "portfolio":
            config["portfolio"].update(value)
        else:
            config[key] = value
    return config
