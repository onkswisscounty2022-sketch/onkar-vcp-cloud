"""Stage 12 - risk engine (Requirement 14).

For each candidate computes entry (pivot), an ATR-based stop, risk per share,
position size from configured capital and risk %, and capital allocation.
Candidates with non-positive risk per share are rejected (Property 6). Also
reports total portfolio exposure across surviving candidates.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

from ..config import Settings
from ..logging_setup import get_logger

logger = get_logger("stages.s12_risk")


@dataclass
class RiskResult:
    candidates: pd.DataFrame       # enriched with entry/stop/size/etc.
    portfolio_exposure: float
    rejected: dict[str, str]


def compute_risk(settings: Settings, candidates: pd.DataFrame) -> RiskResult:
    r = settings.section("risk")
    capital = float(r.get("total_capital", 0))
    risk_pct = float(r.get("risk_per_trade_pct", 1.0))
    atr_mult = float(r.get("atr_stop_multiple", 2.0))
    risk_budget = capital * (risk_pct / 100.0)

    if candidates.empty:
        return RiskResult(candidates.copy(), 0.0, {})

    rows: list[dict] = []
    rejected: dict[str, str] = {}

    for _, c in candidates.iterrows():
        sym = c["symbol"]
        entry = float(c["pivot_price"])
        atr = float(c["atr"]) if pd.notna(c["atr"]) else 0.0

        stop = entry - atr_mult * atr
        risk_per_share = entry - stop

        if risk_per_share <= 0 or entry <= 0:
            rejected[sym] = "non_positive_risk"
            continue

        position_size = int(math.floor(risk_budget / risk_per_share)) if risk_budget > 0 else 0
        capital_alloc = round(position_size * entry, 2)

        enriched = c.to_dict()
        enriched.update(
            {
                "entry": round(entry, 2),
                "stop": round(stop, 2),
                "risk_per_share": round(risk_per_share, 2),
                "position_size": position_size,
                "capital_alloc": capital_alloc,
            }
        )
        rows.append(enriched)

    out = pd.DataFrame(rows)
    exposure = round(float(out["capital_alloc"].sum()), 2) if not out.empty else 0.0
    logger.info(
        "risk engine: %d sized, %d rejected, exposure=%.0f",
        len(out), len(rejected), exposure,
    )
    return RiskResult(candidates=out, portfolio_exposure=exposure, rejected=rejected)
