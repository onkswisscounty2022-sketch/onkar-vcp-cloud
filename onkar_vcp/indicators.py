"""Technical indicators (Requirements 4.2, 4.3, 4.4, 4.5).

Pure functions over pandas Series/DataFrames with no I/O, so they are trivially
unit-testable and reproducible. All windows/spans are passed in by the caller
(sourced from config) rather than hardcoded.

Provided:
- ``ema`` — exponential moving average
- ``roc`` — rate of change (percent)
- ``atr`` — Average True Range (Wilder)
- ``high_52w`` — trailing N-day high
- ``relative_strength`` — stock vs benchmark ratio momentum
- ``ema_rising`` / ``stage2`` — trend-state helpers used by scoring and VCP
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def ema(series: pd.Series, span: int) -> pd.Series:
    """Exponential moving average with the given span."""
    if span <= 0:
        raise ValueError("span must be positive")
    return series.astype(float).ewm(span=span, adjust=False).mean()


def roc(series: pd.Series, window: int) -> pd.Series:
    """Rate of change in percent over ``window`` periods."""
    if window <= 0:
        raise ValueError("window must be positive")
    return series.astype(float).pct_change(periods=window) * 100.0


def atr(df: pd.DataFrame, window: int = 14) -> pd.Series:
    """Wilder's Average True Range over high/low/close columns."""
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)
    prev_close = close.shift(1)

    true_range = pd.concat(
        [
            (high - low),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    # Wilder smoothing == EMA with alpha = 1/window
    return true_range.ewm(alpha=1.0 / window, adjust=False).mean()


def high_52w(series: pd.Series, days: int = 252) -> pd.Series:
    """Trailing high over ``days`` periods (min_periods=1 for short history)."""
    return series.astype(float).rolling(window=days, min_periods=1).max()


def relative_strength(
    stock_close: pd.Series, benchmark_close: pd.Series, window: int = 55
) -> pd.Series:
    """RS as the change in the stock/benchmark price ratio over ``window``."""
    stock = stock_close.astype(float)
    bench = benchmark_close.astype(float)
    # deduplicate both indices before aligning
    stock = stock[~stock.index.duplicated(keep="last")]
    bench = bench[~bench.index.duplicated(keep="last")]
    aligned = pd.concat([stock, bench], axis=1, join="inner")
    aligned.columns = ["stock", "bench"]
    ratio = aligned["stock"] / aligned["bench"].replace(0, np.nan)
    return ratio.pct_change(periods=window) * 100.0


def ema_rising(ema_series: pd.Series, lookback: int = 20) -> bool:
    """True if the EMA is higher now than ``lookback`` periods ago."""
    s = ema_series.dropna()
    if len(s) <= lookback:
        return False
    return bool(s.iloc[-1] > s.iloc[-1 - lookback])


def stage2(close: pd.Series, ema200: pd.Series, rising_lookback: int = 20) -> bool:
    """Stage-2 uptrend gate: price above a rising 200 EMA (Requirement 12.1).

    Returns True when the latest close is above the latest EMA200 AND the EMA200
    is rising over ``rising_lookback`` periods.
    """
    c = close.dropna()
    e = ema200.dropna()
    if c.empty or e.empty:
        return False
    price_above = c.iloc[-1] > e.iloc[-1]
    return bool(price_above and ema_rising(e, rising_lookback))


def near_52w_high_pct(close: pd.Series, high_52w_series: pd.Series) -> float:
    """Latest close as a fraction of the trailing 52-week high (0..1+)."""
    c = close.dropna()
    h = high_52w_series.dropna()
    if c.empty or h.empty or h.iloc[-1] == 0:
        return 0.0
    return float(c.iloc[-1] / h.iloc[-1])
