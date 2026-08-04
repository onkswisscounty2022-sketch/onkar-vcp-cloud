"""Stage 13 - trade decision & confidence (Requirement 15).

Assigns each candidate a confidence percentage from its aligned factors and a
human-readable list of reasons, then sorts candidates by confidence descending
(Property 10). Confidence is a weighted sum of satisfied factors capped at 100.
"""

from __future__ import annotations

import pandas as pd

from ..logging_setup import get_logger
from .s09_momentum_intel import MomentumIntel

logger = get_logger("stages.s13_confidence")

# Factor -> points (sum of all possible == 100)
FACTOR_POINTS = {
    "stage2": 15,
    "top_score": 15,
    "top_sector": 12,
    "top_industry": 10,
    "rs_rising": 12,
    "vcp": 16,
    "at_pivot": 10,
    "volume_dry": 5,
    "accumulation": 5,
}


def rate_confidence(
    candidates: pd.DataFrame,
    vcp_results: pd.DataFrame,
    momentum: MomentumIntel,
) -> pd.DataFrame:
    if candidates.empty:
        out = candidates.copy()
        for col in ("confidence", "reasons"):
            if col not in out.columns:
                out[col] = pd.Series(dtype="object")
        return out

    vcp = vcp_results.set_index("symbol") if not vcp_results.empty else pd.DataFrame()
    emerging = {i["key"] for i in momentum.emerging}
    persistent = {i["key"] for i in momentum.persistent}

    confidences: list[float] = []
    reasons_col: list[list[str]] = []

    for _, c in candidates.iterrows():
        sym = c["symbol"]
        pts = 0.0
        reasons: list[str] = []

        # All 7 gates already passed to reach here — award base points.
        pts += FACTOR_POINTS["stage2"]; reasons.append("Stage 2")

        # Scale top_score points by how far above the minimum the score is.
        # score 80 = min threshold -> 0 bonus, score 100 -> full 15 pts.
        raw_score = float(c["score"])
        score_pts = round(FACTOR_POINTS["top_score"] * max(0.0, (raw_score - 80.0) / 20.0), 1)
        pts += score_pts; reasons.append(f"Score {raw_score:.0f}")

        pts += FACTOR_POINTS["top_sector"]; reasons.append(f"Sector #{int(c['sector_rank'])}")
        pts += FACTOR_POINTS["top_industry"]; reasons.append(f"Industry #{int(c['industry_rank'])}")
        pts += FACTOR_POINTS["rs_rising"]; reasons.append("RS rising")
        pts += FACTOR_POINTS["vcp"]; reasons.append("VCP complete")
        pts += FACTOR_POINTS["at_pivot"]
        reasons.append("Breakout" if bool(c.get("breakout")) else "At pivot")

        # Bonus factors
        if sym in vcp.index and bool(vcp.loc[sym, "volume_dry"]):
            pts += FACTOR_POINTS["volume_dry"]; reasons.append("Volume dry")
        if sym in emerging or sym in persistent:
            pts += FACTOR_POINTS["accumulation"]; reasons.append("Accumulation likely")

        confidences.append(min(round(pts, 1), 100.0))
        reasons_col.append(reasons)

    out = candidates.copy()
    out["confidence"] = confidences
    out["reasons"] = reasons_col
    out = out.sort_values("confidence", ascending=False).reset_index(drop=True)
    logger.info(
        "confidence rated %d candidates; top=%.0f%%",
        len(out), out["confidence"].iloc[0] if len(out) else 0,
    )
    return out
