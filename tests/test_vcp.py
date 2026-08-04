"""Tests for VCP detection (Task 12, Requirement 12).

Builds synthetic price series to exercise the pass path and each reject path:
valid VCP, downtrend (Stage-2 gate), non-contracting, and volume-not-drying.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd

from onkar_vcp.config import load_settings
from onkar_vcp.stages.s10_vcp import detect_vcp, find_swings


def _ramp(start, end, days):
    if days <= 1:
        return [float(end)]
    step = (end - start) / (days - 1)
    return [round(start + step * i, 4) for i in range(days)]


def _build_series(depths_pct, contraction_vols, tail_flat=True):
    """Construct a synthetic base: uptrend then contractions of given depths.

    depths_pct: list like [0.15, 0.08, 0.03] (each contraction depth)
    contraction_vols: volume level assigned to each contraction's down-leg
    """
    closes: list[float] = []
    vols: list[float] = []

    # Prior uptrend (establishes base content)
    up = _ramp(50, 90, 60)
    closes += up
    vols += [1000] * len(up)

    peak = 90.0
    for depth, cvol in zip(depths_pct, contraction_vols):
        # rally up ~11%
        top = peak * 1.11
        up_leg = _ramp(peak, top, 5)
        closes += up_leg
        vols += [1000] * len(up_leg)
        # pull back by depth
        trough = top * (1 - depth)
        down_leg = _ramp(top, trough, 5)
        closes += down_leg
        vols += [cvol] * len(down_leg)
        peak = trough  # next rally starts from the trough

    if tail_flat:
        # tight closes near the last trough
        closes += [round(peak * 1.005, 4), round(peak * 1.008, 4), round(peak * 1.01, 4)]
        vols += [300, 300, 300]

    start = dt.date(2026, 1, 1)
    dates = [start + dt.timedelta(days=i) for i in range(len(closes))]
    df = pd.DataFrame(
        {
            "date": dates,
            "open": closes,
            "high": closes,   # high==low==close is fine for zigzag/depth
            "low": closes,
            "close": closes,
            "volume": vols,
            "adj_close": closes,
        }
    )
    return df


def test_find_swings_alternates():
    highs = [100, 105, 90, 95, 80]
    lows = highs
    swings = find_swings(highs, lows, pct=0.03)
    kinds = [s.kind for s in swings]
    # should alternate H/L
    for a, b in zip(kinds, kinds[1:]):
        assert a != b


def test_valid_vcp_passes():
    settings = load_settings()
    df = _build_series([0.15, 0.08, 0.03], [2000, 1200, 400])
    res = detect_vcp(settings, "GOOD", df, stage2_flag=True)
    assert res.vcp_pass, res.reject_reason
    assert res.num_contractions >= 2
    # depths strictly decreasing
    assert all(res.depths[i] > res.depths[i + 1] for i in range(len(res.depths) - 1))
    assert res.volume_dry
    assert res.pivot_price > 0


def test_downtrend_rejected_by_stage2_gate():
    settings = load_settings()
    df = _build_series([0.15, 0.08, 0.03], [2000, 1200, 400])
    res = detect_vcp(settings, "DOWN", df, stage2_flag=False)
    assert not res.vcp_pass
    assert res.reject_reason == "not_stage2"


def test_non_contracting_rejected():
    settings = load_settings()
    # depths increasing -> not contracting
    df = _build_series([0.03, 0.08, 0.15], [400, 1200, 2000])
    res = detect_vcp(settings, "NC", df, stage2_flag=True)
    assert not res.vcp_pass
    assert res.reject_reason in {"not_contracting", "final_contraction_too_deep(0.150)"}


def test_volume_not_drying_rejected():
    settings = load_settings()
    # decreasing depths but volume stays high in final contraction
    df = _build_series([0.15, 0.08, 0.03], [2000, 2000, 3000])
    res = detect_vcp(settings, "VOL", df, stage2_flag=True)
    assert not res.vcp_pass
    assert res.reject_reason == "volume_not_drying"
