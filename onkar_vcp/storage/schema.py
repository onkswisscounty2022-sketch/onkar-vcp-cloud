"""BigQuery table schemas for the ONKAR VCP Momentum System.

Every snapshot table is partitioned by ``scan_date`` (DATE) so that a single
day's data can be replaced idempotently and date-range queries stay cheap
(Requirements 10.1, 10.2, 10.4). The ``prices`` table is partitioned by
``date`` and clustered by ``symbol`` as the indicator backbone.

This module has no I/O; it only declares schema so it is trivially importable
and testable.
"""

from __future__ import annotations

from dataclasses import dataclass

from google.cloud import bigquery

# Column used for time-partitioning of all daily snapshot tables.
SNAPSHOT_PARTITION_FIELD = "scan_date"
# Column used for the raw prices table.
PRICES_PARTITION_FIELD = "date"


@dataclass(frozen=True)
class TableSpec:
    """Declarative spec for one BigQuery table."""

    name: str
    schema: tuple[bigquery.SchemaField, ...]
    partition_field: str
    clustering_fields: tuple[str, ...] = ()

    def time_partitioning(self) -> bigquery.TimePartitioning:
        return bigquery.TimePartitioning(
            type_=bigquery.TimePartitioningType.DAY,
            field=self.partition_field,
        )


def _f(name: str, field_type: str, mode: str = "NULLABLE") -> bigquery.SchemaField:
    return bigquery.SchemaField(name, field_type, mode=mode)


# --- Raw price backbone -------------------------------------------------------

PRICES = TableSpec(
    name="prices",
    partition_field=PRICES_PARTITION_FIELD,
    clustering_fields=("symbol",),
    schema=(
        _f("symbol", "STRING", "REQUIRED"),
        _f("exchange", "STRING", "REQUIRED"),
        _f("date", "DATE", "REQUIRED"),
        _f("open", "FLOAT64"),
        _f("high", "FLOAT64"),
        _f("low", "FLOAT64"),
        _f("close", "FLOAT64"),
        _f("volume", "INT64"),
        _f("adj_close", "FLOAT64"),
    ),
)

# --- Stage 3 / Stage 4 --------------------------------------------------------

WATCHLIST = TableSpec(
    name="strategy1_watchlist",
    partition_field=SNAPSHOT_PARTITION_FIELD,
    clustering_fields=("symbol",),
    schema=(
        _f("scan_date", "DATE", "REQUIRED"),
        _f("rank", "INT64", "REQUIRED"),
        _f("symbol", "STRING", "REQUIRED"),
        _f("score", "FLOAT64", "REQUIRED"),
    ),
)

STOCK_DETAILS = TableSpec(
    name="strategy1_stock_details",
    partition_field=SNAPSHOT_PARTITION_FIELD,
    clustering_fields=("symbol",),
    schema=(
        _f("scan_date", "DATE", "REQUIRED"),
        _f("symbol", "STRING", "REQUIRED"),
        _f("sector", "STRING"),
        _f("industry", "STRING"),
        _f("score", "FLOAT64"),
        _f("rank", "INT64"),
        _f("ema10", "FLOAT64"),
        _f("ema20", "FLOAT64"),
        _f("ema50", "FLOAT64"),
        _f("ema200", "FLOAT64"),
        _f("roc30", "FLOAT64"),
        _f("roc60", "FLOAT64"),
        _f("stage2", "BOOL"),
        _f("high_52w", "FLOAT64"),
        _f("rs", "FLOAT64"),
    ),
)

# --- Stage 5 / Stage 6 --------------------------------------------------------

SECTOR_HISTORY = TableSpec(
    name="sector_history",
    partition_field=SNAPSHOT_PARTITION_FIELD,
    clustering_fields=("sector",),
    schema=(
        _f("scan_date", "DATE", "REQUIRED"),
        _f("sector", "STRING", "REQUIRED"),
        _f("avg_score", "FLOAT64"),
        _f("stock_count", "INT64"),
        _f("power", "FLOAT64"),
        _f("rank", "INT64"),
    ),
)

INDUSTRY_HISTORY = TableSpec(
    name="industry_history",
    partition_field=SNAPSHOT_PARTITION_FIELD,
    clustering_fields=("industry",),
    schema=(
        _f("scan_date", "DATE", "REQUIRED"),
        _f("industry", "STRING", "REQUIRED"),
        _f("sector", "STRING"),
        _f("avg_score", "FLOAT64"),
        _f("stock_count", "INT64"),
        _f("power", "FLOAT64"),
        _f("rank", "INT64"),
    ),
)

# --- Stage 7 ------------------------------------------------------------------

MARKET_HISTORY = TableSpec(
    name="market_history",
    partition_field=SNAPSHOT_PARTITION_FIELD,
    schema=(
        _f("scan_date", "DATE", "REQUIRED"),
        _f("regime", "STRING", "REQUIRED"),
        _f("breadth_pct", "FLOAT64"),
        _f("index_trend", "STRING"),
    ),
)

# --- Stage 10 -----------------------------------------------------------------

VCP_RESULTS = TableSpec(
    name="vcp_results",
    partition_field=SNAPSHOT_PARTITION_FIELD,
    clustering_fields=("symbol",),
    schema=(
        _f("scan_date", "DATE", "REQUIRED"),
        _f("symbol", "STRING", "REQUIRED"),
        _f("vcp_pass", "BOOL"),
        _f("num_contractions", "INT64"),
        _f("depths", "FLOAT64", "REPEATED"),
        _f("volume_dry", "BOOL"),
        _f("pivot_price", "FLOAT64"),
        _f("base_depth", "FLOAT64"),
        _f("breakout", "BOOL"),
    ),
)

# --- Stage 12 / 13 ------------------------------------------------------------

TRADE_CANDIDATES = TableSpec(
    name="trade_candidates",
    partition_field=SNAPSHOT_PARTITION_FIELD,
    clustering_fields=("symbol",),
    schema=(
        _f("scan_date", "DATE", "REQUIRED"),
        _f("symbol", "STRING", "REQUIRED"),
        _f("confidence", "FLOAT64"),
        _f("entry", "FLOAT64"),
        _f("stop", "FLOAT64"),
        _f("risk_per_share", "FLOAT64"),
        _f("position_size", "INT64"),
        _f("capital_alloc", "FLOAT64"),
        _f("reasons", "STRING", "REPEATED"),
    ),
)

# --- Stage 9 ------------------------------------------------------------------

MOMENTUM_INTEL = TableSpec(
    name="momentum_intel",
    partition_field=SNAPSHOT_PARTITION_FIELD,
    schema=(
        _f("scan_date", "DATE", "REQUIRED"),
        _f("insight_type", "STRING", "REQUIRED"),
        _f("key", "STRING"),
        _f("detail", "STRING"),
        _f("value", "FLOAT64"),
        _f("partial", "BOOL"),
    ),
)

# --- Run bookkeeping ----------------------------------------------------------

RUN_LOG = TableSpec(
    name="run_log",
    partition_field="run_date",
    schema=(
        _f("run_date", "DATE", "REQUIRED"),
        _f("run_id", "STRING", "REQUIRED"),
        _f("start_ts", "TIMESTAMP"),
        _f("end_ts", "TIMESTAMP"),
        _f("status", "STRING"),
        _f("qualified_count", "INT64"),
        _f("watchlist_count", "INT64"),
        _f("candidate_count", "INT64"),
        _f("error", "STRING"),
    ),
)


# Registry of every table the system manages.
ALL_TABLES: tuple[TableSpec, ...] = (
    PRICES,
    WATCHLIST,
    STOCK_DETAILS,
    SECTOR_HISTORY,
    INDUSTRY_HISTORY,
    MARKET_HISTORY,
    VCP_RESULTS,
    TRADE_CANDIDATES,
    MOMENTUM_INTEL,
    RUN_LOG,
)

# Snapshot tables that are replaced per-scan_date idempotently.
SNAPSHOT_TABLES: tuple[TableSpec, ...] = (
    WATCHLIST,
    STOCK_DETAILS,
    SECTOR_HISTORY,
    INDUSTRY_HISTORY,
    MARKET_HISTORY,
    VCP_RESULTS,
    TRADE_CANDIDATES,
    MOMENTUM_INTEL,
)


def table_by_name(name: str) -> TableSpec:
    for spec in ALL_TABLES:
        if spec.name == name:
            return spec
    raise KeyError(f"unknown table: {name}")
