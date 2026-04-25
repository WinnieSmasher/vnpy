from __future__ import annotations

import pandas as pd

from .models import FactorEvaluation, FactorSpec


def compute_builtin_factors(bars: pd.DataFrame) -> pd.DataFrame:
    df = bars.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["symbol", "date"])
    grouped = df.groupby("symbol", group_keys=False)
    df["momentum_20"] = grouped["close"].pct_change(20)
    df["short_reversal_5"] = -grouped["close"].pct_change(5)
    df["volatility_20"] = grouped["close"].pct_change().rolling(20).std().reset_index(level=0, drop=True)
    df["liquidity_20"] = grouped["turnover"].rolling(20).mean().reset_index(level=0, drop=True)
    if "turnover_rate" in df.columns:
        df["turnover_20"] = grouped["turnover_rate"].rolling(20).mean().reset_index(level=0, drop=True)
    else:
        df["turnover_20"] = 0.0
    return df[
        [
            "date",
            "symbol",
            "momentum_20",
            "volatility_20",
            "liquidity_20",
            "turnover_20",
            "short_reversal_5",
        ]
    ]


def evaluate_factor_decay(
    factors: pd.DataFrame,
    forward_returns: pd.DataFrame,
    spec: FactorSpec,
    top_quantile: float = 0.2,
) -> FactorEvaluation:
    merged = factors[["date", "symbol", spec.name]].merge(
        forward_returns[["date", "symbol", "forward_return"]],
        on=["date", "symbol"],
        how="inner",
    )
    merged = merged.dropna(subset=[spec.name, "forward_return"]).copy()

    ics: list[float] = []
    selections: list[set[str]] = []
    for _, frame in merged.groupby("date"):
        if len(frame) < 2:
            continue
        ic = frame[spec.name].corr(frame["forward_return"], method="spearman")
        if pd.notna(ic):
            ics.append(float(ic))

        count = max(1, int(len(frame) * top_quantile))
        selected = set(frame.sort_values(spec.name, ascending=False).head(count)["symbol"])
        selections.append(selected)

    mean_ic = float(pd.Series(ics).mean()) if ics else 0.0
    abs_mean_ic = abs(mean_ic)

    turnover_values: list[float] = []
    for previous, current in zip(selections, selections[1:], strict=False):
        denom = max(len(previous | current), 1)
        turnover_values.append(1 - len(previous & current) / denom)
    turnover = float(pd.Series(turnover_values).mean()) if turnover_values else 0.0

    if ics:
        ic_series = pd.Series(ics)
        monthly_stability = float((ic_series.abs() > spec.min_abs_ic).mean())
    else:
        monthly_stability = 0.0

    disabled_reason = ""
    enabled = spec.enabled
    if abs_mean_ic < spec.min_abs_ic:
        enabled = False
        disabled_reason = "IC_DECAY"
    elif turnover > spec.max_turnover:
        enabled = False
        disabled_reason = "TURNOVER_TOO_HIGH"

    return FactorEvaluation(
        name=spec.name,
        mean_ic=mean_ic,
        abs_mean_ic=abs_mean_ic,
        turnover=turnover,
        monthly_stability=monthly_stability,
        enabled=enabled,
        disabled_reason=disabled_reason,
    )
