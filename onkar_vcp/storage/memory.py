"""In-memory store that mimics BigQueryStore for local smoke tests.

Implements the same interface the pipeline uses (ensure_dataset, ensure_tables,
write_snapshot, read_range, append_run_log, has_any_prices) but keeps everything
in pandas DataFrames. No GCP, no network. Used by scripts/run_smoke.py and the
integration test to verify wiring end-to-end.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd

from . import schema as sch


class InMemoryStore:
    def __init__(self) -> None:
        self.tables: dict[str, pd.DataFrame] = {}
        self.run_logs: list[dict] = []

    # --- schema management (no-ops) ---
    def ensure_dataset(self) -> None:
        pass

    def ensure_tables(self, specs=None) -> None:
        pass

    # --- state checks ---
    def has_any_prices(self) -> bool:
        df = self.tables.get("prices")
        return df is not None and not df.empty

    # --- writes ---
    def write_snapshot(self, table_name: str, rows: pd.DataFrame, scan_date: dt.date) -> int:
        spec = sch.table_by_name(table_name)
        pf = spec.partition_field
        df = rows.copy() if rows is not None else pd.DataFrame()
        if not df.empty:
            df[pf] = scan_date
        existing = self.tables.get(table_name)
        if existing is not None and not existing.empty:
            existing = existing[existing[pf] != scan_date]
            self.tables[table_name] = pd.concat([existing, df], ignore_index=True)
        else:
            self.tables[table_name] = df
        return len(df)

    def append_run_log(self, row: dict) -> None:
        self.run_logs.append(row)

    # --- reads ---
    def read_range(self, table_name: str, start: dt.date, end: dt.date, columns=None) -> pd.DataFrame:
        df = self.tables.get(table_name)
        if df is None or df.empty:
            return pd.DataFrame()
        spec = sch.table_by_name(table_name)
        pf = spec.partition_field
        mask = (df[pf] >= start) & (df[pf] <= end)
        out = df[mask].copy()
        return out[list(columns)] if columns else out
