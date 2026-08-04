"""Tests for price validation and quarantine (Task 3.2, Requirement 2.7)."""

from __future__ import annotations

import datetime as dt

import pandas as pd

from onkar_vcp.data.validate import validate_prices


def _row(symbol, o, h, l, c, v):
    return {
        "symbol": symbol,
        "exchange": "NSE",
        "date": dt.date(2026, 6, 30),
        "open": o,
        "high": h,
        "low": l,
        "close": c,
        "volume": v,
        "adj_close": c,
    }


def test_clean_rows_pass():
    df = pd.DataFrame([_row("A", 100, 110, 95, 105, 1000)])
    res = validate_prices(df)
    assert res.n_clean == 1
    assert res.n_quarantined == 0


def test_high_less_than_low_quarantined():
    df = pd.DataFrame([_row("B", 100, 90, 110, 105, 1000)])
    res = validate_prices(df)
    assert res.n_clean == 0
    assert "high_lt_low" in res.quarantined.iloc[0]["quarantine_reason"]


def test_negative_volume_quarantined():
    df = pd.DataFrame([_row("C", 100, 110, 95, 105, -5)])
    res = validate_prices(df)
    assert res.n_quarantined == 1
    assert "negative_volume" in res.quarantined.iloc[0]["quarantine_reason"]


def test_missing_ohlc_quarantined():
    df = pd.DataFrame([_row("D", None, 110, 95, 105, 1000)])
    res = validate_prices(df)
    assert res.n_quarantined == 1
    assert "missing_ohlc" in res.quarantined.iloc[0]["quarantine_reason"]


def test_bad_bounds_quarantined():
    # high (108) below close (120) -> bad bounds
    df = pd.DataFrame([_row("E", 100, 108, 95, 120, 1000)])
    res = validate_prices(df)
    assert res.n_quarantined == 1
    assert "bad_bounds" in res.quarantined.iloc[0]["quarantine_reason"]


def test_mixed_frame_splits():
    df = pd.DataFrame(
        [
            _row("GOOD", 100, 110, 95, 105, 1000),
            _row("BADVOL", 100, 110, 95, 105, -1),
        ]
    )
    res = validate_prices(df)
    assert res.n_clean == 1
    assert res.n_quarantined == 1
    assert res.clean.iloc[0]["symbol"] == "GOOD"
