"""Stage 1 - universe filter (Requirement 3).

Reduces the symbol master to the qualified universe using the per-symbol
feature snapshot: minimum history, minimum liquidity, minimum traded value.
ETF/index exclusion already happened in universe construction. Each excluded
symbol's failing condition is recorded for auditability (Requirement 3.6).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ..config import Settings
from ..logging_setup import get_logger

logger = get_logger("stages.s01_filter")


@dataclass
class FilterResult:
    qualified: list[str]
    exclusions: dict[str, str] = field(default_factory=dict)  # symbol -> reason

    @property
    def qualified_count(self) -> int:
        return len(self.qualified)


def filter_universe(
    settings: Settings,
    symbol_master: pd.DataFrame,
    features: pd.DataFrame,
) -> FilterResult:
    """Return the qualified universe and per-symbol exclusion reasons."""
    uf = settings.section("universe_filter")
    min_days = int(uf.get("min_history_days", 200))
    min_vol = float(uf.get("min_avg_volume", 0))
    min_tv = float(uf.get("min_avg_traded_value", 0))

    qualified: list[str] = []
    exclusions: dict[str, str] = {}

    master_symbols = symbol_master["symbol"].astype(str).tolist()

    for sym in master_symbols:
        if sym not in features.index:
            exclusions[sym] = "no_price_data"
            continue
        row = features.loc[sym]

        if row["history_days"] < min_days:
            exclusions[sym] = f"insufficient_history({int(row['history_days'])}<{min_days})"
            continue
        if row["avg_volume_20"] < min_vol:
            exclusions[sym] = "low_liquidity"
            continue
        if row["avg_traded_value_20"] < min_tv:
            exclusions[sym] = "low_traded_value"
            continue

        qualified.append(sym)

    logger.info(
        "universe filter: %d qualified, %d excluded (of %d)",
        len(qualified),
        len(exclusions),
        len(master_symbols),
    )
    return FilterResult(qualified=qualified, exclusions=exclusions)
