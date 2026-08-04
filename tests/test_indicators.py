"""Tests for the indicators library (Task 4)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from onkar_vcp import indicators as ind


def test_ema_matches_pandas_ewm():
    s = pd.Series([1, 2, 3, 4, 5], dtype=float)
    expected = s.ewm(span=3, adjust=False).mean()
    pd.testing.assert_series_equal(ind.ema(s, 3), expected)


def test_ema_constant_series_is_constant():
    s = pd.Series([10.0] * 50)
    e = ind.ema(s, 20)
    assert abs(e.iloc[-1] - 10.0) < 1e-9


def test_roc_simple():
    s = pd.Series([100, 110], dtype=float)
    r = ind.roc(s, 1)
    assert abs(r.iloc[-1] - 10.0) < 1e-9


def test_atr_positive_and_reasonable():
    df = pd.DataFrame(
        {
            "high": [11, 12, 13, 14, 15],
            "low": [9, 10, 11, 12, 13],
            "close": [10, 11, 12, 13, 14],
        },
        dtype=float,
    )
    a = ind.atr(df, window=3)
    assert (a.dropna() > 0).all()


def test_high_52w_is_running_max():
    s = pd.Series([10, 20, 15, 25, 5], dtype=float)
    h = ind.high_52w(s, days=252)
    assert list(h) == [10, 20, 20, 25, 25]


def test_stage2_true_for_uptrend():
    # steadily rising series -> price above rising EMA200
    close = pd.Series(np.linspace(100, 200, 260))
    ema200 = ind.ema(close, 200)
    assert ind.stage2(close, ema200, rising_lookback=20) is True


def test_stage2_false_for_downtrend():
    close = pd.Series(np.linspace(200, 100, 260))
    ema200 = ind.ema(close, 200)
    assert ind.stage2(close, ema200, rising_lookback=20) is False


def test_relative_strength_outperformance_positive():
    # stock doubles while benchmark flat -> positive RS change
    stock = pd.Series(np.linspace(100, 200, 100))
    bench = pd.Series([100.0] * 100)
    rs = ind.relative_strength(stock, bench, window=55)
    assert rs.iloc[-1] > 0


def test_near_52w_high_fraction():
    close = pd.Series([90.0])
    h = pd.Series([100.0])
    assert abs(ind.near_52w_high_pct(close, h) - 0.9) < 1e-9
