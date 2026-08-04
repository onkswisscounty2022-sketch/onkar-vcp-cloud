"""BigQuery client wrapper: dataset/table management and idempotent writes.

Provides:
- ``ensure_dataset`` / ``ensure_tables`` — create the dataset and all tables.
- ``write_snapshot`` — idempotent per-date replacement (delete-partition-then-
  insert) so re-running a date never duplicates rows (Requirement 10.3).
- ``read_range`` — date-range reads for historical analysis (Requirement 10.4).

The write path deletes existing rows for the given ``scan_date`` then loads the
new rows, all keyed to that date, guaranteeing idempotency. The delete+load are
sequenced so a re-run for the same date converges to the same table state.
"""

from __future__ import annotations

import datetime as dt
from typing import Iterable, Sequence

import pandas as pd
from google.cloud import bigquery
from google.cloud.exceptions import NotFound

from ..logging_setup import get_logger
from . import schema as sch

logger = get_logger("storage.bq")


class BigQueryStore:
    """Thin, testable wrapper around a BigQuery dataset."""

    def __init__(
        self,
        project_id: str,
        dataset: str,
        location: str = "asia-south1",
        client: bigquery.Client | None = None,
    ) -> None:
        self.project_id = project_id
        self.dataset = dataset
        self.location = location
        self._client = client or bigquery.Client(
            project=project_id, location=location
        )

    @property
    def client(self) -> bigquery.Client:
        return self._client

    def dataset_ref(self) -> str:
        return f"{self.project_id}.{self.dataset}"

    def table_id(self, name: str) -> str:
        return f"{self.project_id}.{self.dataset}.{name}"

    # --- schema management ----------------------------------------------------

    def ensure_dataset(self) -> None:
        """Create the dataset if it does not already exist."""
        ds_id = self.dataset_ref()
        try:
            self._client.get_dataset(ds_id)
            logger.info("dataset exists: %s", ds_id)
        except NotFound:
            ds = bigquery.Dataset(ds_id)
            ds.location = self.location
            self._client.create_dataset(ds, exists_ok=True)
            logger.info("created dataset: %s", ds_id)

    def ensure_tables(self, specs: Iterable[sch.TableSpec] | None = None) -> None:
        """Create any missing tables from the schema registry."""
        for spec in specs or sch.ALL_TABLES:
            tid = self.table_id(spec.name)
            try:
                self._client.get_table(tid)
                logger.info("table exists: %s", spec.name)
            except NotFound:
                table = bigquery.Table(tid, schema=list(spec.schema))
                table.time_partitioning = spec.time_partitioning()
                if spec.clustering_fields:
                    table.clustering_fields = list(spec.clustering_fields)
                self._client.create_table(table, exists_ok=True)
                logger.info("created table: %s", spec.name)

    # --- writes ---------------------------------------------------------------

    def write_snapshot(
        self,
        table_name: str,
        rows: pd.DataFrame,
        scan_date: dt.date,
    ) -> int:
        """Idempotently write a day's snapshot for ``table_name``.

        Deletes any existing rows for ``scan_date`` then loads ``rows``.
        Returns the number of rows written. If ``rows`` is empty the partition
        is still cleared so a re-run produces a consistent (empty) state.
        """
        spec = sch.table_by_name(table_name)
        part_field = spec.partition_field
        tid = self.table_id(table_name)

        self._delete_partition(tid, part_field, scan_date)

        if rows is None or rows.empty:
            logger.info("snapshot %s %s: 0 rows (partition cleared)", table_name, scan_date)
            return 0

        # Ensure the partition column is present and set to scan_date.
        df = rows.copy()
        df[part_field] = scan_date

        job_config = bigquery.LoadJobConfig(
            schema=list(spec.schema),
            write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
        )
        job = self._client.load_table_from_dataframe(df, tid, job_config=job_config)
        job.result()  # wait for completion
        logger.info("snapshot %s %s: wrote %d rows", table_name, scan_date, len(df))
        return len(df)

    def _delete_partition(
        self, table_id: str, part_field: str, scan_date: dt.date
    ) -> None:
        query = f"DELETE FROM `{table_id}` WHERE {part_field} = @d"
        cfg = bigquery.QueryJobConfig(
            query_parameters=[bigquery.ScalarQueryParameter("d", "DATE", scan_date)]
        )
        try:
            self._client.query(query, job_config=cfg).result()
        except NotFound:
            # Table not created yet: nothing to delete.
            logger.info("no existing table to clear for %s", table_id)

    def append_run_log(self, row: dict) -> None:
        """Insert a single run_log row (append-only bookkeeping)."""
        tid = self.table_id(sch.RUN_LOG.name)
        errors = self._client.insert_rows_json(tid, [row])
        if errors:
            logger.error("run_log insert errors: %s", errors)

    # --- reads ----------------------------------------------------------------

    def read_range(
        self,
        table_name: str,
        start: dt.date,
        end: dt.date,
        columns: Sequence[str] | None = None,
    ) -> pd.DataFrame:
        """Read rows of a snapshot table within [start, end] inclusive."""
        spec = sch.table_by_name(table_name)
        cols = ", ".join(columns) if columns else "*"
        tid = self.table_id(table_name)
        query = (
            f"SELECT {cols} FROM `{tid}` "
            f"WHERE {spec.partition_field} BETWEEN @start AND @end "
            f"ORDER BY {spec.partition_field}"
        )
        cfg = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("start", "DATE", start),
                bigquery.ScalarQueryParameter("end", "DATE", end),
            ]
        )
        return self._client.query(query, job_config=cfg).result().to_dataframe(
            create_bqstorage_client=False
        )

    def has_any_prices(self) -> bool:
        """Return True if the prices table has at least one row.

        Used to decide whether first-run backfill is needed (Requirement 2.4).
        """
        tid = self.table_id(sch.PRICES.name)
        try:
            query = f"SELECT 1 FROM `{tid}` LIMIT 1"
            result = list(self._client.query(query).result())
            return len(result) > 0
        except NotFound:
            return False
