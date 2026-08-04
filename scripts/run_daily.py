"""Daily entrypoint - invoked by the systemd timer at 20:00 IST.

Runs the full pipeline for the most recent trading day (or an explicit date).

Usage:
    python scripts/run_daily.py [--date YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys

from onkar_vcp.pipeline import run_pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the ONKAR VCP daily pipeline.")
    parser.add_argument(
        "--date",
        type=lambda s: dt.date.fromisoformat(s),
        default=None,
        help="explicit trading date (YYYY-MM-DD); defaults to latest trading day",
    )
    args = parser.parse_args()
    summary = run_pipeline(requested_date=args.date)
    status = summary.get("status")
    print(summary)
    # non-zero exit on failure so systemd marks the unit failed
    return 0 if status in ("success", "skipped") else 1


if __name__ == "__main__":
    sys.exit(main())
