"""Stage 3 - Top-100 watchlist (Requirement 5).

Keeps the top N (default 100) stocks by rank from the scored universe. Reports
universe and watchlist sizes as distinct values so they are never coerced equal
(Requirement 5.3 / Correctness Property 3).
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ..config import Settings
from ..logging_setup import get_logger

logger = get_logger("stages.s03_watchlist")


@dataclass
class WatchlistResult:
    watchlist: pd.DataFrame        # scored rows for the top-N, ranked
    universe_size: int
    watchlist_size: int


def build_watchlist(settings: Settings, scored: pd.DataFrame) -> WatchlistResult:
    """Select the top-N ranked stocks as the watchlist."""
    top_n = int(settings.top_n)
    universe_size = len(scored)

    if scored.empty:
        return WatchlistResult(scored.copy(), 0, 0)

    watchlist = scored.sort_values("rank").head(top_n).copy()
    watchlist_size = len(watchlist)

    if watchlist_size < top_n:
        logger.info(
            "qualified universe (%d) smaller than top_n (%d); watchlist=%d",
            universe_size,
            top_n,
            watchlist_size,
        )

    logger.info("watchlist built: universe=%d watchlist=%d", universe_size, watchlist_size)
    return WatchlistResult(
        watchlist=watchlist,
        universe_size=universe_size,
        watchlist_size=watchlist_size,
    )
