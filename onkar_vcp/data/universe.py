"""Symbol universe construction (Requirements 2.6, 3.4, 6.2).

Builds the tradable symbol master from ingested prices:
- excludes ETFs/indices/unsuitable instruments by keyword
- deduplicates symbols listed on both exchanges, preferring NSE
- attaches sector/industry from a mapping file, labeling unknowns

Series/instrument-type filtering happens earlier in ``ingest.py``; this layer
handles cross-exchange dedup, keyword exclusion, and classification.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..config import Settings
from ..logging_setup import get_logger

logger = get_logger("data.universe")

UNKNOWN = "Unknown"


@dataclass(frozen=True)
class SectorMap:
    """symbol -> (sector, industry) lookup with Unknown fallback."""

    _by_symbol: dict[str, tuple[str, str]]

    def lookup(self, symbol: str) -> tuple[str, str]:
        return self._by_symbol.get(symbol.upper(), (UNKNOWN, UNKNOWN))

    def __len__(self) -> int:
        return len(self._by_symbol)


def load_sector_map(settings: Settings) -> SectorMap:
    path = Path(settings.get("mapping", "sector_map_file", default="config/sector_map.csv"))
    if not path.exists():
        logger.warning("sector map file not found: %s (all Unknown)", path)
        return SectorMap({})
    df = pd.read_csv(path)
    mapping: dict[str, tuple[str, str]] = {}
    for _, row in df.iterrows():
        sym = str(row["symbol"]).strip().upper()
        sector = str(row.get("sector", UNKNOWN)).strip() or UNKNOWN
        industry = str(row.get("industry", UNKNOWN)).strip() or UNKNOWN
        mapping[sym] = (sector, industry)
    logger.info("loaded sector map: %d symbols", len(mapping))
    return SectorMap(mapping)


def _is_excluded(symbol: str, keywords: list[str]) -> bool:
    up = symbol.upper()
    return any(kw.upper() in up for kw in keywords)


def build_symbol_master(
    settings: Settings, latest_prices: pd.DataFrame
) -> pd.DataFrame:
    """Build the deduplicated, classified symbol master from a day's prices.

    Args:
        latest_prices: canonical price rows for the most recent date across
            all exchanges (used to establish which symbols exist and where).

    Returns a DataFrame: symbol, exchange, sector, industry.
    """
    if latest_prices.empty:
        return pd.DataFrame(columns=["symbol", "exchange", "sector", "industry"])

    keywords = settings.get("universe_filter", "exclude_keywords", default=[])
    prefer = str(settings.get("data", "prefer_exchange", default="NSE")).upper()

    df = latest_prices[["symbol", "exchange"]].drop_duplicates().copy()
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()

    # Keyword exclusion (ETFs/indices/etc.).
    before = len(df)
    df = df[~df["symbol"].apply(lambda s: _is_excluded(s, keywords))]
    logger.info("keyword exclusion removed %d symbols", before - len(df))

    # Dedup across exchanges, preferring the configured exchange.
    df["_pref"] = (df["exchange"].str.upper() == prefer).astype(int)
    df = (
        df.sort_values(["symbol", "_pref"], ascending=[True, False])
        .drop_duplicates(subset="symbol", keep="first")
        .drop(columns="_pref")
        .reset_index(drop=True)
    )

    # Attach sector/industry.
    smap = load_sector_map(settings)
    sectors, industries, unknown = [], [], 0
    for sym in df["symbol"]:
        sec, ind = smap.lookup(sym)
        if sec == UNKNOWN:
            unknown += 1
        sectors.append(sec)
        industries.append(ind)
    df["sector"] = sectors
    df["industry"] = industries

    if unknown:
        logger.warning("%d/%d symbols have Unknown sector/industry", unknown, len(df))
    logger.info("symbol master built: %d symbols", len(df))
    return df[["symbol", "exchange", "sector", "industry"]]
