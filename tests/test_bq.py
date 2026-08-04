"""Tests for the BigQuery storage layer (Task 2).

These use a mocked BigQuery client so no cloud calls occur. They verify the
idempotent write contract: a snapshot write deletes the partition for the given
date before loading new rows, and an empty frame still clears the partition.
"""

from __future__ import annotations

import datetime as dt
from unittest.mock import MagicMock, call

import pandas as pd

from onkar_vcp.storage import schema as sch
from onkar_vcp.storage.bq import BigQueryStore


def _make_store() -> tuple[BigQueryStore, MagicMock]:
    client = MagicMock(name="bq_client")
    # load_table_from_dataframe returns a job with a .result() method
    load_job = MagicMock(name="load_job")
    load_job.result.return_value = None
    client.load_table_from_dataframe.return_value = load_job
    # query(...).result() chain
    query_job = MagicMock(name="query_job")
    query_job.result.return_value = []
    client.query.return_value = query_job
    store = BigQueryStore(
        project_id="proj", dataset="onkar_vcp", location="asia-south1", client=client
    )
    return store, client


def test_write_snapshot_deletes_then_loads():
    store, client = _make_store()
    df = pd.DataFrame(
        {"rank": [1, 2], "symbol": ["ADANIENT", "TCS"], "score": [95.0, 90.0]}
    )
    scan_date = dt.date(2026, 6, 30)

    written = store.write_snapshot("strategy1_watchlist", df, scan_date)

    assert written == 2
    # DELETE query issued for the partition
    assert client.query.called
    delete_sql = client.query.call_args_list[0].args[0]
    assert "DELETE FROM" in delete_sql
    assert "scan_date = @d" in delete_sql
    # then a load happened
    assert client.load_table_from_dataframe.called
    loaded_df = client.load_table_from_dataframe.call_args.args[0]
    # partition column injected and set to scan_date
    assert (loaded_df["scan_date"] == scan_date).all()


def test_write_snapshot_empty_clears_partition():
    store, client = _make_store()
    written = store.write_snapshot(
        "strategy1_watchlist", pd.DataFrame(), dt.date(2026, 6, 30)
    )
    assert written == 0
    # delete still issued, but no load
    assert client.query.called
    assert not client.load_table_from_dataframe.called


def test_idempotency_two_writes_same_date():
    """Writing twice for the same date issues a delete each time, so the final
    table state equals a single write (delete-then-load convergence)."""
    store, client = _make_store()
    df = pd.DataFrame({"rank": [1], "symbol": ["ADANIENT"], "score": [95.0]})
    d = dt.date(2026, 6, 30)

    store.write_snapshot("strategy1_watchlist", df, d)
    store.write_snapshot("strategy1_watchlist", df, d)

    # two deletes (one per write) precede loads
    delete_calls = [
        c for c in client.query.call_args_list if "DELETE FROM" in c.args[0]
    ]
    assert len(delete_calls) == 2
    assert client.load_table_from_dataframe.call_count == 2


def test_ensure_tables_creates_missing():
    from google.cloud.exceptions import NotFound

    store, client = _make_store()
    client.get_table.side_effect = NotFound("missing")
    store.ensure_tables([sch.WATCHLIST])
    assert client.create_table.called


def test_snapshot_registry_covers_expected_tables():
    names = {t.name for t in sch.SNAPSHOT_TABLES}
    assert "strategy1_watchlist" in names
    assert "vcp_results" in names
    assert "trade_candidates" in names
    # prices and run_log are NOT per-date snapshot-replaced tables
    assert "prices" not in names
    assert "run_log" not in names
