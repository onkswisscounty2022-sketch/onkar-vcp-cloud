"""Local smoke test - run the FULL pipeline with synthetic data, no GCP/network.

Purpose: prove Stages 1-14 wire together and execute end-to-end before spending
anything on a VM. Uses the in-memory store and monkeypatches data ingestion with
generated prices. Delivery (Gmail/Discord) safely no-ops because no secrets are
configured locally.

Usage:
    python scripts/run_smoke.py
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from onkar_vcp import pipeline
from onkar_vcp.config import load_settings
from onkar_vcp.storage.memory import InMemoryStore


def _ramp(start, end, days):
    if days <= 1:
        return [float(end)]
    step = (end - start) / (days - 1)
    return [round(start + step * i, 4) for i in range(days)]


def _bars(closes, vols, start_date):
    dates = [start_date + dt.timedelta(days=i) for i in range(len(closes))]
    return pd.DataFrame(
        {
            "date": dates,
            "open": closes,
            "high": [round(c * 1.003, 4) for c in closes],
            "low": [round(c * 0.997, 4) for c in closes],
            "close": closes,
            "volume": vols,
            "adj_close": closes,
        }
    )


def _plain_uptrend(sym, start_date, days=320, top=140.0, seed=0):
    rng = np.random.default_rng(seed)
    base = np.linspace(50, top, days)
    noise = rng.normal(0, 0.4, days)
    closes = [round(max(float(base[i] + noise[i]), 1.0), 4) for i in range(days)]
    vols = [1_000_000] * days
    df = _bars(closes, vols, start_date)
    df["symbol"] = sym
    df["exchange"] = "NSE"
    return df


def _vcp_stock(sym, start_date):
    """A prior uptrend followed by contracting bases ending near the pivot."""
    closes: list[float] = []
    vols: list[float] = []
    up = _ramp(40, 90, 220)          # long strong uptrend -> Stage 2, high RS
    closes += up
    vols += [800_000] * len(up)

    peak = 90.0
    for depth, cvol in ((0.15, 2_000_000), (0.08, 1_200_000), (0.03, 400_000)):
        top = round(peak * 1.11, 4)
        up_leg = _ramp(peak, top, 5)
        closes += up_leg
        vols += [900_000] * len(up_leg)
        trough = round(top * (1 - depth), 4)
        down_leg = _ramp(top, trough, 5)
        closes += down_leg
        vols += [cvol] * len(down_leg)
        peak = trough

    # tight closes near the pivot (final-contraction high), not a breakout
    pivot_area = closes[-1]
    tail = [round(pivot_area * 1.01, 4), round(pivot_area * 1.012, 4), round(pivot_area * 1.014, 4)]
    closes += tail
    vols += [300_000, 300_000, 300_000]

    df = _bars(closes, vols, start_date)
    df["symbol"] = sym
    df["exchange"] = "NSE"
    return df


def build_synthetic(end_date: dt.date) -> pd.DataFrame:
    days = 320
    start = end_date - dt.timedelta(days=days - 1)
    frames = []
    for i in range(10):
        frames.append(_plain_uptrend(f"UP{i}", start, days=days, top=120 + i * 3, seed=i))
    # a few VCP-shaped names (fewer days -> pad by starting later is fine)
    for j in range(3):
        vdf = _vcp_stock(f"VCP{j}", end_date - dt.timedelta(days=len(_vcp_stock('x', end_date)) - 1))
        frames.append(vdf)
    allp = pd.concat(frames, ignore_index=True)
    # clip everything to <= end_date
    return allp[allp["date"] <= end_date].reset_index(drop=True)


def main() -> int:
    settings = load_settings()
    end_date = dt.date(2026, 6, 30)   # a Tuesday (trading day)
    prices = build_synthetic(end_date)

    store = InMemoryStore()
    store.tables["prices"] = prices.copy()

    # monkeypatch network ingest to return the target day's rows
    original = pipeline.fetch_all_exchanges
    pipeline.fetch_all_exchanges = lambda _s, _d, use_cache=True: prices[prices["date"] == _d].copy()

    try:
        summary = pipeline.run_pipeline(requested_date=end_date, settings=settings, store=store)
    finally:
        pipeline.fetch_all_exchanges = original

    print("\n================ SMOKE RESULT ================")
    print("status         :", summary.get("status"))
    print("error          :", summary.get("error"))
    print("qualified      :", summary.get("qualified_count"))
    print("watchlist      :", summary.get("watchlist_count"))
    print("candidates     :", summary.get("candidate_count"))
    print("--- snapshot tables written ---")
    for name, df in store.tables.items():
        print(f"  {name:28s} rows={len(df)}")
    if "vcp_results" in store.tables:
        vp = store.tables["vcp_results"]
        print("VCP passes     :", int(vp["vcp_pass"].sum()) if not vp.empty else 0)
    if store.run_logs:
        print("run_log status :", store.run_logs[-1]["status"])
    print("==============================================\n")
    return 0 if summary.get("status") in ("success", "skipped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
