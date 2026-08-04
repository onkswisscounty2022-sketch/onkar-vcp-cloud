"""Stage 5 - sector intelligence (Requirement 7).

Aggregates watchlist stock details by sector: average score, stock count,
sector power, and deterministic rank. Power reflects both quality (avg score)
and participation (stock count):

    power = avg_score * (stock_count ** power_count_exponent) * power_scale

Ranks are assigned by power descending, ties broken by sector name.
"""

from __future__ import annotations

import pandas as pd

from ..config import Settings
from ..logging_setup import get_logger

logger = get_logger("stages.s05_sector_intel")

SECTOR_COLUMNS = ["sector", "avg_score", "stock_count", "power", "rank"]


def aggregate_sectors(settings: Settings, stock_details: pd.DataFrame) -> pd.DataFrame:
    exponent = float(settings.get("aggregation", "power_count_exponent", default=0.5))
    scale = float(settings.get("aggregation", "power_scale", default=1.0))

    if stock_details.empty:
        return pd.DataFrame(columns=SECTOR_COLUMNS)

    # Exclude Unknown sector from rankings — Unknown stocks are counted but
    # not ranked so they don't crowd out real sectors in reports.
    known = stock_details[stock_details["sector"] != "Unknown"]
    unknown_count = len(stock_details) - len(known)
    if unknown_count:
        logger.warning(
            "%d watchlist stocks have Unknown sector — excluded from sector rankings",
            unknown_count,
        )

    if known.empty:
        return pd.DataFrame(columns=SECTOR_COLUMNS)

    grp = known.groupby("sector").agg(
        avg_score=("score", "mean"),
        stock_count=("score", "size"),
    ).reset_index()

    grp["power"] = (grp["avg_score"] * (grp["stock_count"] ** exponent) * scale).round(2)
    grp["avg_score"] = grp["avg_score"].round(2)
    grp = grp.sort_values(["power", "sector"], ascending=[False, True]).reset_index(drop=True)
    grp["rank"] = grp.index + 1

    logger.info("aggregated %d sectors (%d Unknown excluded)", len(grp), unknown_count)
    return grp[SECTOR_COLUMNS]
