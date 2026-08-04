"""Tests for pipeline helpers (Task 17).

Full end-to-end runs require BigQuery + network and are exercised on the VM.
Here we test the pure helpers: trading-day resolution and candidate framing.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd

from onkar_vcp.config import HolidayCalendar
from onkar_vcp.pipeline import _candidates_frame, resolve_target_date


def test_resolve_target_date_skips_weekend():
    cal = HolidayCalendar(holidays=frozenset(), skip_weekends=True)
    # 2026-07-04 is Saturday -> requested returns None
    assert resolve_target_date(cal, dt.date(2026, 7, 4)) is None
    # Wednesday is fine
    assert resolve_target_date(cal, dt.date(2026, 7, 1)) == dt.date(2026, 7, 1)


def test_resolve_target_date_holiday():
    cal = HolidayCalendar(holidays=frozenset({dt.date(2026, 8, 15)}), skip_weekends=True)
    assert resolve_target_date(cal, dt.date(2026, 8, 15)) is None


def test_candidates_frame_empty():
    out = _candidates_frame(pd.DataFrame())
    assert list(out.columns) == [
        "symbol", "confidence", "entry", "stop", "risk_per_share",
        "position_size", "capital_alloc", "reasons",
    ]
    assert out.empty


def test_candidates_frame_selects_columns():
    rated = pd.DataFrame(
        [{"symbol": "X", "confidence": 90.0, "entry": 100.0, "stop": 96.0,
          "risk_per_share": 4.0, "position_size": 100, "capital_alloc": 10000.0,
          "reasons": ["Stage 2"], "extra": "ignored"}]
    )
    out = _candidates_frame(rated)
    assert "extra" not in out.columns
    assert out.iloc[0]["symbol"] == "X"
