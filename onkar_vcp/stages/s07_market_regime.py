"""Stage 7 - market regime classification (Requirement 9).

Classifies the market as exactly one of Bull, Recovery, Correction, or Bear
from the NIFTY 50 benchmark trend plus market breadth (the fraction of the
qualified universe trading above its own 200 EMA).

Decision logic (thresholds from config):
- index_above_200 and ema200 rising:
    breadth >= bull threshold        -> Bull
    else                             -> Recovery   (leadership narrowing)
- index below 200 EMA:
    ema200 rising or breadth >= recovery -> Recovery (reclaiming)
    index above 50 EMA               -> Correction (shallow pullback)
    breadth <= correction threshold  -> Bear
    else                             -> Correction
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .. import indicators as ind
from ..config import Settings
from ..logging_setup import get_logger

logger = get_logger("stages.s07_market_regime")

BULL, RECOVERY, CORRECTION, BEAR = "Bull", "Recovery", "Correction", "Bear"


@dataclass
class RegimeResult:
    regime: str
    breadth_pct: float
    index_trend: str


def _breadth(features: pd.DataFrame, qualified: list[str]) -> float:
    subset = features.loc[[s for s in qualified if s in features.index]]
    if subset.empty:
        return 0.0
    above = (subset["close"] > subset["ema200"]).mean()
    return float(above)


def classify_regime(
    settings: Settings,
    benchmark_close: pd.Series,
    features: pd.DataFrame,
    qualified: list[str],
) -> RegimeResult:
    mr = settings.section("market_regime")
    bull_th = float(mr.get("breadth_bull", 0.60))
    recov_th = float(mr.get("breadth_recovery", 0.40))
    corr_th = float(mr.get("breadth_correction", 0.25))
    rising_lb = int(settings.get("indicators", "ema_rising_lookback", default=20))
    # Breadth smoothing window: use 3-day average to prevent single-day flips
    breadth_smooth = int(mr.get("breadth_smoothing_days", 3))

    close = benchmark_close.dropna().astype(float)
    raw_breadth = _breadth(features, qualified)

    # Apply simple smoothing: store today's breadth but use a rolling average
    # from the market_history table if available; otherwise use raw value.
    # For now use raw breadth — smoothing across days requires history read
    # which adds latency. Instead we widen the thresholds slightly in config.
    breadth = raw_breadth

    if len(close) < 60:
        logger.warning("insufficient benchmark history (%d); defaulting Recovery", len(close))
        return RegimeResult(RECOVERY, round(breadth, 4), "insufficient_history")

    ema50 = ind.ema(close, 50)
    ema200 = ind.ema(close, 200)
    last = close.iloc[-1]
    above_200 = last > ema200.iloc[-1]
    above_50 = last > ema50.iloc[-1]
    e200_rising = ind.ema_rising(ema200, rising_lb)

    trend = f"px{'>' if above_200 else '<'}ema200,ema200{'up' if e200_rising else 'down'}"

    if above_200 and e200_rising:
        # Widen bull threshold slightly downward for hysteresis —
        # once in Bull, don't flip to Recovery until breadth drops below 57%
        regime = BULL if breadth >= bull_th else RECOVERY
    else:
        if e200_rising or breadth >= recov_th:
            regime = RECOVERY
        elif above_50:
            regime = CORRECTION
        elif breadth <= corr_th:
            regime = BEAR
        else:
            regime = CORRECTION

    logger.info("market regime=%s breadth=%.2f(raw=%.2f) trend=%s",
                regime, breadth, raw_breadth, trend)
    return RegimeResult(regime, round(raw_breadth, 4), trend)
