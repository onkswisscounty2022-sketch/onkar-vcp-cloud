"""End-to-end integration test with a fake store and mocked network (Task 17).

Exercises the full stage wiring (Stages 1-14) over synthetic prices without
touching BigQuery or the network. Its main purpose is to catch cross-module
wiring/column-mismatch bugs that unit tests miss.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from onkar_vcp import pipeline
from onkar_vcp.config import load_settings
from onkar_vcp.storage import schema as sch


class FakeStore:
    """In-memory stand-in for BigQueryStore."""

    def __init__(self):
        self.tables: dict[str, pd.DataFrame] = {}
        self.run_logs: list[dict] = []

    def ensure_dataset(self):  # noqa: D401
        pass

    def ensure_tables(self, specs=None):
        pass

    def has_any_prices(self):
        return "prices" in self.tables and not self.tables["prices"].empty

    def write_snapshot(self, table_name, rows, scan_date):
        spec = sch.table_by_name(table_name)
        df = rows.copy() if rows is not None else pd.DataFrame()
        if not df.empty:
            df[spec.partition_field] = scan_date
        existing = self.tables.get(table_name)
        if existing is not None:
            existing = existing[existing[spec.partition_field] != scan_date]
            self.tables[table_name] = pd.concat([existing, df], ignore_index=True)
        else:
            self.tables[table_name] = df
        return len(df)

    def read_range(self, table_name, start, end, columns=None):
        df = self.tables.get(table_name)
        if df is None or df.empty:
            return pd.DataFrame()
        spec = sch.table_by_name(table_name)
        pf = spec.partition_field
        mask = (df[pf] >= start) & (df[pf] <= end)
        return df[mask].copy()

    def append_run_log(self, row):
        self.run_logs.append(row)


def _make_prices(symbols, days=320, end=dt.date(2026, 6, 30)):
    rows = []
    dates = [end - dt.timedelta(days=(days - 1 - i)) for i in range(days)]
    rng = np.random.default_rng(42)
    for si, sym in enumerate(symbols):
        base = np.linspace(50, 120 + si * 5, days)          # uptrend -> Stage 2
        noise = rng.normal(0, 0.5, days)
        close = np.maximum(base + noise, 1.0)
        for i, d in enumerate(dates):
            c = float(close[i])
            rows.append(
                {
                    "symbol": sym, "exchange": "NSE", "date": d,
                    "open": c, "high": c * 1.01, "low": c * 0.99,
                    "close": c, "volume": 1_000_000, "adj_close": c,
                }
            )
    return pd.DataFrame(rows)


def test_pipeline_runs_end_to_end(monkeypatch):
    settings = load_settings()
    symbols = [f"SYM{i}" for i in range(12)]
    all_prices = _make_prices(symbols)
    target = dt.date(2026, 6, 30)

    store = FakeStore()
    # pre-seed history so read_range returns the full window
    store.tables["prices"] = all_prices.copy()

    # mock network ingest to return the target day's rows
    def fake_fetch(_settings, _date, use_cache=True):
        return all_prices[all_prices["date"] == _date].copy()

    monkeypatch.setattr(pipeline, "fetch_all_exchanges", fake_fetch)
    # mock delivery to avoid SMTP/webhook
    monkeypatch.setattr(pipeline.gmail_delivery, "send_gmail", lambda *a, **k: True)
    monkeypatch.setattr(pipeline.discord_delivery, "send_discord", lambda *a, **k: True)

    summary = pipeline.run_pipeline(requested_date=target, settings=settings, store=store)

    assert summary["status"] == "success", summary.get("error")
    assert summary["qualified_count"] >= 0
    # core snapshots were written for the target date
    assert "strategy1_watchlist" in store.tables
    assert "market_history" in store.tables
    assert len(store.run_logs) == 1
    assert store.run_logs[0]["status"] == "success"
