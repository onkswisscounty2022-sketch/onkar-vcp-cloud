"""One-time historical backfill (Requirement 2.4).

Replays roughly ``data.backfill_months`` of official NSE/BSE bhavcopy into the
BigQuery ``prices`` table so the intelligence layer works from day one. Guarded
to run only when the prices table is empty, unless ``--force`` is passed.

Usage:
    python scripts/init_backfill.py [--end YYYY-MM-DD] [--force]

Because it downloads ~125 daily files, individual day failures (e.g. a missing
holiday file) are logged and skipped rather than aborting the whole backfill.
"""

from __future__ import annotations

import argparse
import datetime as dt

from onkar_vcp.config import load_holidays, load_settings
from onkar_vcp.data.ingest import IngestError, fetch_all_exchanges
from onkar_vcp.data.validate import validate_prices
from onkar_vcp.dates import last_n_months_start, trading_days_between
from onkar_vcp.logging_setup import configure_logging, get_logger
from onkar_vcp.storage.bq import BigQueryStore

logger = get_logger("scripts.backfill")


def run_backfill(end: dt.date, force: bool = False) -> None:
    settings = load_settings()
    configure_logging(settings.get("logging", "level", default="INFO"))
    calendar = load_holidays(
        skip_weekends=bool(settings.get("run", "skip_on_weekends", default=True))
    )

    store = BigQueryStore(
        project_id=settings.gcp_project_id,
        dataset=settings.bq_dataset,
        location=settings.bq_location,
    )
    store.ensure_dataset()
    store.ensure_tables()

    if store.has_any_prices() and not force:
        logger.info("prices table already populated; skipping backfill (use --force to override)")
        return

    months = int(settings.get("data", "backfill_months", default=6))
    start = last_n_months_start(end, months)
    days = trading_days_between(start, end, calendar)
    logger.info("backfilling %d trading days: %s .. %s", len(days), start, end)

    total_rows = 0
    failed_days = 0
    for day in days:
        try:
            raw = fetch_all_exchanges(settings, day, use_cache=True)
        except IngestError as exc:
            failed_days += 1
            logger.warning("skipping %s: %s", day, exc)
            continue
        result = validate_prices(raw)
        written = store.write_snapshot("prices", result.clean, day)
        total_rows += written

    logger.info(
        "backfill complete: %d rows across %d days (%d days failed/skipped)",
        total_rows,
        len(days) - failed_days,
        failed_days,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed 6 months of price history.")
    parser.add_argument(
        "--end",
        type=lambda s: dt.date.fromisoformat(s),
        default=dt.date.today(),
        help="last date to backfill (YYYY-MM-DD); defaults to today",
    )
    parser.add_argument(
        "--force", action="store_true", help="run even if prices already exist"
    )
    args = parser.parse_args()
    run_backfill(end=args.end, force=args.force)


if __name__ == "__main__":
    main()
