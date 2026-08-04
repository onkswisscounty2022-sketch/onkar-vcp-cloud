"""Stage 6 - industry intelligence (Requirement 8).

Aggregates watchlist stock details by industry: average score, stock count,
industry power, and deterministic rank. Same power formula as sectors. The
sector each industry belongs to is carried through for reporting.
"""

from __future__ import annotations

import pandas as pd

from ..config import Settings
from ..logging_setup import get_logger

logger = get_logger("stages.s06_industry_intel")

INDUSTRY_COLUMNS = ["industry", "sector", "avg_score", "stock_count", "power", "rank"]


def aggregate_industries(settings: Settings, stock_details: pd.DataFrame) -> pd.DataFrame:
    exponent = float(settings.get("aggregation", "power_count_exponent", default=0.5))
    scale = float(settings.get("aggregation", "power_scale", default=1.0))

    if stock_details.empty:
        return pd.DataFrame(columns=INDUSTRY_COLUMNS)

    # Exclude Unknown industry from rankings — same reason as sector intel.
    known = stock_details[stock_details["industry"] != "Unknown"]
    unknown_count = len(stock_details) - len(known)
    if unknown_count:
        logger.warning(
            "%d watchlist stocks have Unknown industry — excluded from industry rankings",
            unknown_count,
        )

    if known.empty:
        return pd.DataFrame(columns=INDUSTRY_COLUMNS)

    grp = known.groupby("industry").agg(
        sector=("sector", "first"),
        avg_score=("score", "mean"),
        stock_count=("score", "size"),
    ).reset_index()

    grp["power"] = (grp["avg_score"] * (grp["stock_count"] ** exponent) * scale).round(2)
    grp["avg_score"] = grp["avg_score"].round(2)
    grp = grp.sort_values(["power", "industry"], ascending=[False, True]).reset_index(drop=True)
    grp["rank"] = grp.index + 1

    logger.info("aggregated %d industries (%d Unknown excluded)", len(grp), unknown_count)
    return grp[INDUSTRY_COLUMNS]
