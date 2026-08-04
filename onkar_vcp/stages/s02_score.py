"""Stage 2 - stock scoring and ranking (Requirement 4).

Scores each qualified stock 0-100 using six weighted factors:
    Stage-2 Trend 30, Relative Strength 25, Momentum 15,
    Near 52-Week High 15, Liquidity 10, Volume 5.

Each factor is normalized to 0..1, multiplied by its weight (weights sum to
100), and summed, so the total is 0..100. Cross-sectional factors (RS,
momentum, liquidity, volume) use percentile ranks across the qualified
universe; structural factors (Stage-2 trend, near-52w-high) are absolute.

Ranking is deterministic: score desc, then RS desc, then symbol asc
(Requirements 4.6, 4.7).
"""

from __future__ import annotations

import pandas as pd

from ..config import Settings
from ..logging_setup import get_logger

logger = get_logger("stages.s02_score")


def _percentile_rank(series: pd.Series) -> pd.Series:
    """Rank to [0,1]; NaNs map to 0. Single-element -> 1.0."""
    s = series.astype(float)
    if len(s) <= 1:
        return pd.Series([1.0] * len(s), index=s.index)
    return s.rank(pct=True, na_option="bottom").fillna(0.0)


def _stage2_trend_factor(row: pd.Series) -> float:
    """Absolute 0..1 trend-structure score from EMA stack and price position."""
    close = row["close"]
    e10, e20, e50, e200 = row["ema10"], row["ema20"], row["ema50"], row["ema200"]
    score = 0.0
    # Price above 200 EMA (primary Stage-2 condition)
    if pd.notna(e200) and close > e200:
        score += 0.40
    # Proper EMA stack (short above long)
    if pd.notna(e10) and pd.notna(e20) and pd.notna(e50) and pd.notna(e200):
        if e10 >= e20 >= e50 >= e200:
            score += 0.30
        elif e20 >= e50 >= e200:
            score += 0.15
    # Stage-2 boolean (rising 200 EMA + price above), computed in features
    if bool(row.get("stage2", False)):
        score += 0.30
    return min(score, 1.0)


def score_universe(
    settings: Settings,
    features: pd.DataFrame,
    qualified: list[str],
) -> pd.DataFrame:
    """Score and rank the qualified universe.

    Returns a DataFrame indexed by symbol with columns:
        score, rank, and the individual factor contributions.
    """
    weights = settings.weights
    assert weights is not None

    df = features.loc[[s for s in qualified if s in features.index]].copy()
    if df.empty:
        return pd.DataFrame(
            columns=["score", "rank", "rs"]
        )

    # --- normalize factors to 0..1 ---
    f_stage2 = df.apply(_stage2_trend_factor, axis=1)

    f_rs = _percentile_rank(df["rs"])

    # momentum: blend of ROC30 and ROC60 percentiles
    mom_blend = df[["roc30", "roc60"]].mean(axis=1)
    f_mom = _percentile_rank(mom_blend)

    # near 52w high: close / high_52w, clipped to [0,1]
    f_near = (df["close"] / df["high_52w"]).clip(lower=0.0, upper=1.0).fillna(0.0)

    f_liq = _percentile_rank(df["avg_traded_value_20"])
    f_vol = _percentile_rank(df["avg_volume_20"])

    score = (
        f_stage2 * weights.stage2_trend
        + f_rs * weights.relative_strength
        + f_mom * weights.momentum
        + f_near * weights.near_52w_high
        + f_liq * weights.liquidity
        + f_vol * weights.volume
    )

    out = pd.DataFrame(
        {
            "score": score.round(4),
            "f_stage2_trend": (f_stage2 * weights.stage2_trend).round(4),
            "f_relative_strength": (f_rs * weights.relative_strength).round(4),
            "f_momentum": (f_mom * weights.momentum).round(4),
            "f_near_52w_high": (f_near * weights.near_52w_high).round(4),
            "f_liquidity": (f_liq * weights.liquidity).round(4),
            "f_volume": (f_vol * weights.volume).round(4),
            "rs": df["rs"],
        },
        index=df.index,
    )

    # deterministic ranking: score desc, rs desc, symbol asc
    out = out.reset_index().rename(columns={"index": "symbol"})
    if "symbol" not in out.columns:
        out = out.rename(columns={out.columns[0]: "symbol"})
    out = out.sort_values(
        by=["score", "rs", "symbol"], ascending=[False, False, True]
    ).reset_index(drop=True)
    out["rank"] = out.index + 1
    out = out.set_index("symbol")

    logger.info("scored %d stocks; top score=%.2f", len(out), out["score"].iloc[0])
    return out
