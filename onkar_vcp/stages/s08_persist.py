"""Stage 8 - persist daily snapshots to BigQuery (Requirements 10, 1.6).

Writes the day's snapshot tables idempotently. Called only after Stages 1-7
have succeeded so a partial run never corrupts history (Correctness Property 9).
Each frame is coerced to its table's schema columns before writing; the storage
layer replaces the ``scan_date`` partition atomically per table.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd

from ..logging_setup import get_logger
from ..storage.bq import BigQueryStore

logger = get_logger("stages.s08_persist")


def _watchlist_frame(watchlist: pd.DataFrame) -> pd.DataFrame:
    if watchlist.empty:
        return pd.DataFrame(columns=["rank", "symbol", "score"])
    # Index is named "symbol" after scoring — reset_index gives it as a column
    # directly. The old rename({"index": "symbol"}) silently failed when the
    # index already had a name, leaving the symbol column missing in BQ history.
    df = watchlist.reset_index()
    if "symbol" not in df.columns and df.columns[0] != "symbol":
        df = df.rename(columns={df.columns[0]: "symbol"})
    return df[["rank", "symbol", "score"]].copy()


def persist_core_snapshots(
    store: BigQueryStore,
    scan_date: dt.date,
    watchlist: pd.DataFrame,
    stock_details: pd.DataFrame,
    sector_agg: pd.DataFrame,
    industry_agg: pd.DataFrame,
    regime_row: dict,
) -> dict[str, int]:
    """Persist Stage 3-7 snapshots. Returns rows written per table."""
    written: dict[str, int] = {}
    written["strategy1_watchlist"] = store.write_snapshot(
        "strategy1_watchlist", _watchlist_frame(watchlist), scan_date
    )
    written["strategy1_stock_details"] = store.write_snapshot(
        "strategy1_stock_details", stock_details.copy(), scan_date
    )
    written["sector_history"] = store.write_snapshot(
        "sector_history", sector_agg.copy(), scan_date
    )
    written["industry_history"] = store.write_snapshot(
        "industry_history", industry_agg.copy(), scan_date
    )
    written["market_history"] = store.write_snapshot(
        "market_history", pd.DataFrame([regime_row]), scan_date
    )
    logger.info("persisted core snapshots for %s: %s", scan_date, written)
    return written


def persist_analysis_snapshots(
    store: BigQueryStore,
    scan_date: dt.date,
    vcp_results: pd.DataFrame | None = None,
    candidates: pd.DataFrame | None = None,
    momentum: pd.DataFrame | None = None,
) -> dict[str, int]:
    """Persist Stage 9-13 outputs (best-effort, after core snapshots)."""
    written: dict[str, int] = {}
    if vcp_results is not None:
        written["vcp_results"] = store.write_snapshot(
            "vcp_results", vcp_results.copy(), scan_date
        )
    if candidates is not None:
        written["trade_candidates"] = store.write_snapshot(
            "trade_candidates", candidates.copy(), scan_date
        )
    if momentum is not None:
        written["momentum_intel"] = store.write_snapshot(
            "momentum_intel", momentum.copy(), scan_date
        )
    logger.info("persisted analysis snapshots for %s: %s", scan_date, written)
    return written
