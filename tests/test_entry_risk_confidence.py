"""Tests for Stage 11 entry, Stage 12 risk, Stage 13 confidence."""

from __future__ import annotations

import pandas as pd

from onkar_vcp.config import load_settings
from onkar_vcp.stages.s09_momentum_intel import MomentumIntel
from onkar_vcp.stages.s11_entry import evaluate_entries
from onkar_vcp.stages.s12_risk import compute_risk
from onkar_vcp.stages.s13_confidence import rate_confidence


def _setup():
    settings = load_settings()
    stock_details = pd.DataFrame(
        [
            {"symbol": "GOOD", "sector": "Energy", "industry": "Power",
             "score": 95.0, "rank": 1, "stage2": True},
            {"symbol": "BADSCORE", "sector": "Energy", "industry": "Power",
             "score": 50.0, "rank": 50, "stage2": True},
        ]
    )
    sector_agg = pd.DataFrame([{"sector": "Energy", "rank": 1}])
    industry_agg = pd.DataFrame([{"industry": "Power", "rank": 1}])
    vcp = pd.DataFrame(
        [
            {"symbol": "GOOD", "vcp_pass": True, "pivot_price": 100.0,
             "breakout": True, "volume_dry": True},
            {"symbol": "BADSCORE", "vcp_pass": True, "pivot_price": 100.0,
             "breakout": True, "volume_dry": True},
        ]
    )
    features = pd.DataFrame(
        {
            "rs": [10.0, 10.0], "rs_prev": [5.0, 5.0],
            "close": [100.0, 100.0], "atr": [2.0, 2.0],
        },
        index=["GOOD", "BADSCORE"],
    )
    return settings, stock_details, sector_agg, industry_agg, vcp, features


def test_entry_gates_pass_and_fail():
    settings, sd, sec, ind, vcp, feats = _setup()
    res = evaluate_entries(settings, sd, sec, ind, vcp, feats, regime="Bull")
    assert list(res.candidates["symbol"]) == ["GOOD"]
    assert "score(" in res.failures["BADSCORE"]


def test_entry_blocked_by_regime():
    settings, sd, sec, ind, vcp, feats = _setup()
    res = evaluate_entries(settings, sd, sec, ind, vcp, feats, regime="Bear")
    assert res.candidates.empty
    assert all("regime" in v for v in res.failures.values())


def test_risk_sizing_and_rejection():
    settings, sd, sec, ind, vcp, feats = _setup()
    entry = evaluate_entries(settings, sd, sec, ind, vcp, feats, regime="Bull")
    risk = compute_risk(settings, entry.candidates)
    row = risk.candidates.iloc[0]
    assert row["risk_per_share"] > 0
    assert row["position_size"] >= 0
    assert row["entry"] == 100.0
    # capital 20L, risk 1% = 20000 budget; risk/share = 2*ATR=4 -> 5000 shares
    assert row["position_size"] == 5000


def test_risk_rejects_zero_atr():
    settings, sd, sec, ind, vcp, feats = _setup()
    entry = evaluate_entries(settings, sd, sec, ind, vcp, feats, regime="Bull")
    entry.candidates.loc[:, "atr"] = 0.0
    risk = compute_risk(settings, entry.candidates)
    assert risk.candidates.empty
    assert "GOOD" in risk.rejected


def test_confidence_sorted_desc():
    settings, sd, sec, ind, vcp, feats = _setup()
    entry = evaluate_entries(settings, sd, sec, ind, vcp, feats, regime="Bull")
    risk = compute_risk(settings, entry.candidates)
    mi = MomentumIntel(emerging=[{"key": "GOOD"}])
    rated = rate_confidence(risk.candidates, vcp, mi)
    assert "confidence" in rated.columns
    assert rated["confidence"].is_monotonic_decreasing
    assert rated.iloc[0]["confidence"] > 0
    # GOOD got accumulation bonus + volume dry -> 100
    assert rated.iloc[0]["confidence"] == 100.0
