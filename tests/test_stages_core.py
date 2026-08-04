"""Tests for Stage 1 filter, Stage 2 scoring, Stage 3 watchlist, Stage 7 regime."""

from __future__ import annotations

import numpy as np
import pandas as pd

from onkar_vcp.config import load_settings
from onkar_vcp.stages.s01_filter import filter_universe
from onkar_vcp.stages.s02_score import score_universe
from onkar_vcp.stages.s03_watchlist import build_watchlist
from onkar_vcp.stages.s07_market_regime import classify_regime


def _features(symbols, **overrides):
    """Build a features frame with sane defaults per symbol."""
    rows = {}
    for i, s in enumerate(symbols):
        rows[s] = {
            "history_days": 250,
            "close": 100.0 + i,
            "avg_volume_20": 1_000_000,
            "avg_traded_value_20": 100_000_000,
            "ema10": 105.0, "ema20": 103.0, "ema50": 101.0, "ema200": 90.0,
            "roc30": 10.0 + i, "roc60": 20.0 + i,
            "atr": 2.0, "high_52w": 110.0 + i, "near_52w_high": 0.95,
            "rs": 5.0 + i, "rs_prev": 4.0, "stage2": True,
        }
    df = pd.DataFrame(rows).T
    for k, v in overrides.items():
        df[k] = v
    return df


def test_filter_subset_and_exclusions():
    settings = load_settings()
    feats = _features(["A", "B", "C"])
    feats.loc["B", "history_days"] = 100          # too little history
    feats.loc["C", "avg_traded_value_20"] = 1.0   # too illiquid
    master = pd.DataFrame({"symbol": ["A", "B", "C"], "exchange": "NSE",
                           "sector": "X", "industry": "Y"})
    res = filter_universe(settings, master, feats)
    assert res.qualified == ["A"]
    assert "insufficient_history" in res.exclusions["B"]
    assert res.exclusions["C"] == "low_traded_value"


def test_scoring_range_and_determinism():
    settings = load_settings()
    syms = [f"S{i}" for i in range(10)]
    feats = _features(syms)
    scored1 = score_universe(settings, feats, syms)
    scored2 = score_universe(settings, feats, syms)
    # deterministic
    pd.testing.assert_frame_equal(scored1, scored2)
    # scores within 0..100
    assert scored1["score"].between(0, 100).all()
    # ranks are 1..n unique
    assert sorted(scored1["rank"].tolist()) == list(range(1, len(syms) + 1))


def test_watchlist_top_n_and_distinct_sizes():
    settings = load_settings()
    syms = [f"S{i}" for i in range(150)]
    feats = _features(syms)
    scored = score_universe(settings, feats, syms)
    res = build_watchlist(settings, scored)
    assert res.universe_size == 150
    assert res.watchlist_size == 100        # capped at top_n
    assert res.universe_size != res.watchlist_size


def test_watchlist_fewer_than_top_n():
    settings = load_settings()
    syms = [f"S{i}" for i in range(20)]
    feats = _features(syms)
    scored = score_universe(settings, feats, syms)
    res = build_watchlist(settings, scored)
    assert res.watchlist_size == 20


def test_regime_bull_when_uptrend_and_broad():
    settings = load_settings()
    # rising benchmark -> above rising ema200
    bench = pd.Series(np.linspace(100, 200, 260))
    feats = _features([f"S{i}" for i in range(10)])  # all above ema200 -> breadth 1.0
    res = classify_regime(settings, bench, feats, list(feats.index))
    assert res.regime == "Bull"
    assert res.breadth_pct == 1.0


def test_regime_bear_when_downtrend_and_narrow():
    settings = load_settings()
    bench = pd.Series(np.linspace(200, 100, 260))
    feats = _features([f"S{i}" for i in range(10)], close=50.0, ema200=90.0)  # all below ema200
    res = classify_regime(settings, bench, feats, list(feats.index))
    assert res.regime == "Bear"
