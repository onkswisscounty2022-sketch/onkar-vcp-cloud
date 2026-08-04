"""Per-symbol feature snapshots computed from price history.

Turns the long ``prices`` frame (many symbols x many dates) into a single
per-symbol row of the latest indicator values that Stages 1 and 2 consume:
history length, liquidity, EMA stack, ROC, 52w-high proximity, RS, Stage-2
flag, and per-symbol price history retained for VCP (Stage 10).

Computed once per run to avoid recomputing indicators in every stage.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from . import indicators as ind
from .config import Settings
from .logging_setup import get_logger

logger = get_logger("features")


@dataclass
class SymbolFrames:
    """Per-symbol price history keyed by symbol (sorted ascending by date)."""

    frames: dict[str, pd.DataFrame]

    def get(self, symbol: str) -> pd.DataFrame | None:
        return self.frames.get(symbol)


def split_by_symbol(prices: pd.DataFrame) -> SymbolFrames:
    """Split the long prices frame into per-symbol, date-sorted frames."""
    frames: dict[str, pd.DataFrame] = {}
    for sym, g in prices.groupby("symbol"):
        frames[str(sym)] = g.sort_values("date").reset_index(drop=True)
    return SymbolFrames(frames)


def compute_features(
    settings: Settings,
    symbol_frames: SymbolFrames,
    benchmark_close: pd.Series,
) -> pd.DataFrame:
    """Compute the latest per-symbol feature row for every symbol.

    Args:
        benchmark_close: NIFTY 500 close series indexed by date, for RS.

    Returns a DataFrame indexed by symbol with columns used downstream:
        history_days, close, avg_volume_20, avg_traded_value_20,
        ema10/20/50/200, roc30, roc60, atr, high_52w, near_52w_high,
        rs, rs_prev, stage2.
    """
    ema_spans = settings.get("indicators", "ema_spans", default=[10, 20, 50, 200])
    roc_windows = settings.get("indicators", "roc_windows", default=[30, 60])
    atr_window = int(settings.get("indicators", "atr_window", default=14))
    high_days = int(settings.get("indicators", "high_52w_days", default=252))
    rs_window = int(settings.get("indicators", "rs_window", default=55))
    rising_lb = int(settings.get("indicators", "ema_rising_lookback", default=20))
    # rs_rising_lookback: how many periods back to compare RS for "rising" check
    # Uses the dedicated entry.rs_rising_lookback (default 10 days)
    rs_rising_lb = int(settings.get("entry", "rs_rising_lookback", default=10))

    rows: list[dict] = []
    for sym, df in symbol_frames.frames.items():
        if df.empty:
            continue
        close = df["close"].astype(float)
        n = len(df)

        emas = {span: ind.ema(close, span) for span in ema_spans}
        rocs = {w: ind.roc(close, w) for w in roc_windows}
        atr_series = ind.atr(df, atr_window) if n >= 2 else pd.Series([float("nan")])
        h52 = ind.high_52w(close, high_days)

        # RS vs benchmark (needs aligned dates)
        stock_indexed = close.copy()
        stock_indexed.index = pd.to_datetime(df["date"])
        rs_series = ind.relative_strength(stock_indexed, benchmark_close, rs_window)
        rs_now = float(rs_series.iloc[-1]) if len(rs_series.dropna()) else float("nan")
        rs_prev = (
            float(rs_series.dropna().iloc[-1 - rs_rising_lb])
            if len(rs_series.dropna()) > rs_rising_lb
            else float("nan")
        )

        vol = df["volume"].astype(float)
        traded_value = (close * vol)
        avg_vol_20 = float(vol.tail(20).mean()) if n >= 1 else 0.0
        avg_tv_20 = float(traded_value.tail(20).mean()) if n >= 1 else 0.0

        ema200 = emas.get(200, pd.Series([float("nan")]))

        rows.append(
            {
                "symbol": sym,
                "history_days": n,
                "close": float(close.iloc[-1]),
                "avg_volume_20": avg_vol_20,
                "avg_traded_value_20": avg_tv_20,
                "ema10": _last(emas.get(10)),
                "ema20": _last(emas.get(20)),
                "ema50": _last(emas.get(50)),
                "ema200": _last(ema200),
                "roc30": _last(rocs.get(30)),
                "roc60": _last(rocs.get(60)),
                "atr": _last(atr_series),
                "high_52w": _last(h52),
                "near_52w_high": ind.near_52w_high_pct(close, h52),
                "rs": rs_now,
                "rs_prev": rs_prev,
                "stage2": ind.stage2(close, ema200, rising_lb),
            }
        )

    features = pd.DataFrame(rows).set_index("symbol") if rows else pd.DataFrame()
    logger.info("computed features for %d symbols", len(features))
    return features


def _last(series: pd.Series | None) -> float:
    if series is None:
        return float("nan")
    s = series.dropna()
    return float(s.iloc[-1]) if len(s) else float("nan")
