"""Stage 10 - VCP (Volatility Contraction Pattern) detection (Requirement 12).

Implements the stakeholder's VCP rules:

Phase 1 (mandatory gate): stock must be in Stage 2 (200 EMA rising AND price
    above 200 EMA). Otherwise rejected immediately.
Phase 2: >= 2-3 successive contractions, each shallower than the previous
    (~15% -> 8-10% -> 3-5%).
Phase 3: volume dries in each contraction; final contraction volume near-dead.
Phase 4: price near the 10-20 EMA in the final contraction; a tight closing
    pattern (3-day tight close or inside bar); pivot = high of the mother candle;
    entry trigger = buy above the pivot. Breakout = close > pivot on >=1.5x vol.

Swing detection uses a percentage zigzag on the high/low series. Kept pure
(no I/O) for unit testing on synthetic price series.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .. import indicators as ind
from ..config import Settings
from ..logging_setup import get_logger

logger = get_logger("stages.s10_vcp")


@dataclass
class VcpResult:
    symbol: str
    vcp_pass: bool = False
    num_contractions: int = 0
    depths: list[float] = field(default_factory=list)
    volume_dry: bool = False
    pivot_price: float = float("nan")
    base_depth: float = float("nan")
    breakout: bool = False
    reject_reason: str = ""

    def to_row(self) -> dict:
        return {
            "symbol": self.symbol,
            "vcp_pass": self.vcp_pass,
            "num_contractions": self.num_contractions,
            "depths": [round(d, 4) for d in self.depths],
            "volume_dry": self.volume_dry,
            "pivot_price": self.pivot_price,
            "base_depth": self.base_depth,
            "breakout": self.breakout,
        }


@dataclass
class _Swing:
    idx: int
    price: float
    kind: str  # 'H' or 'L'


def find_swings(highs: list[float], lows: list[float], pct: float) -> list[_Swing]:
    """Percentage zigzag: alternating swing highs (H) and lows (L)."""
    n = len(highs)
    if n < 2:
        return []
    swings: list[_Swing] = []
    direction = 0  # 0 unknown, 1 up-leg, -1 down-leg

    # Bug fix: initialise from the first non-flat candle to avoid a flat
    # day-0 preventing the first swing from ever being detected.
    start = 0
    for start in range(n):
        if highs[start] > lows[start]:
            break

    cur_high, cur_high_i = highs[start], start
    cur_low, cur_low_i = lows[start], start

    for i in range(start + 1, n):
        if highs[i] > cur_high:
            cur_high, cur_high_i = highs[i], i
        if lows[i] < cur_low:
            cur_low, cur_low_i = lows[i], i

        if direction >= 0 and cur_high > 0 and (cur_high - lows[i]) / cur_high >= pct:
            # reversal down: register the swing high
            swings.append(_Swing(cur_high_i, cur_high, "H"))
            direction = -1
            cur_low, cur_low_i = lows[i], i
        elif direction <= 0 and cur_low > 0 and (highs[i] - cur_low) / cur_low >= pct:
            # reversal up: register the swing low
            swings.append(_Swing(cur_low_i, cur_low, "L"))
            direction = 1
            cur_high, cur_high_i = highs[i], i

    return swings


def _contractions(swings: list[_Swing]) -> list[tuple[_Swing, _Swing]]:
    """Extract (high -> next low) pairs as contractions in time order."""
    pairs: list[tuple[_Swing, _Swing]] = []
    i = 0
    while i < len(swings) - 1:
        if swings[i].kind == "H" and swings[i + 1].kind == "L":
            pairs.append((swings[i], swings[i + 1]))
            i += 2
        else:
            i += 1
    return pairs


def detect_vcp(
    settings: Settings, symbol: str, df: pd.DataFrame, stage2_flag: bool
) -> VcpResult:
    """Run VCP detection for one symbol over its price history."""
    cfg = settings.section("vcp")
    result = VcpResult(symbol=symbol)

    # Phase 1: mandatory Stage-2 gate
    if not stage2_flag:
        result.reject_reason = "not_stage2"
        return result

    window = int(cfg.get("base_window_days", 130))
    base = df.sort_values("date").tail(window).reset_index(drop=True)
    if len(base) < 30:
        result.reject_reason = "insufficient_base_history"
        return result

    highs = base["high"].astype(float).tolist()
    lows = base["low"].astype(float).tolist()
    closes = base["close"].astype(float)
    volumes = base["volume"].astype(float)

    prom = float(cfg.get("swing_prominence_pct", 0.03))
    swings = find_swings(highs, lows, prom)
    pairs = _contractions(swings)

    min_c = int(cfg.get("min_contractions", 2))
    max_c = int(cfg.get("max_contractions", 4))

    if len(pairs) < min_c:
        result.reject_reason = f"too_few_contractions({len(pairs)})"
        return result

    # Use the last up-to-max_c contractions as the base
    pairs = pairs[-max_c:]
    depths = [(h.price - l.price) / h.price for h, l in pairs if h.price > 0]
    result.depths = depths
    result.num_contractions = len(depths)

    # Fix #2: Relax strictly decreasing rule — allow 1 non-contracting step
    # out of N contractions. Indian mid-cap bases are messier than textbook VCP.
    # Requirement: at least (N-1) out of N pairs must be shallower than previous,
    # AND the final depth must always be shallower than the first depth.
    violations = sum(
        1 for i in range(len(depths) - 1) if depths[i] <= depths[i + 1]
    )
    max_violations = 1 if len(depths) >= 3 else 0
    if violations > max_violations:
        result.reject_reason = "not_contracting"
        return result
    # First depth must still be deeper than last depth overall
    if depths[0] <= depths[-1]:
        result.reject_reason = "not_contracting"
        return result

    # final depth should be tight (within the shallowest configured band)
    depth_bands = cfg.get("depth_bands", [[0.10, 0.20], [0.06, 0.12], [0.02, 0.06]])
    final_band_max = float(depth_bands[-1][1])
    if depths[-1] > final_band_max:
        result.reject_reason = f"final_contraction_too_deep({depths[-1]:.3f})"
        return result

    result.base_depth = max(depths)

    # Phase 3: volume dryness across contractions + final near-dead
    contraction_vols = []
    for h, l in pairs:
        seg = volumes.iloc[h.idx : l.idx + 1]
        contraction_vols.append(float(seg.mean()) if len(seg) else float("nan"))
    base_avg_vol = float(volumes.mean()) if len(volumes) else 0.0
    dry_threshold = float(cfg.get("volume_dry_threshold", 0.60))

    vols_non_increasing = all(
        contraction_vols[i] >= contraction_vols[i + 1] - 1e-9
        for i in range(len(contraction_vols) - 1)
    )
    final_dry = (
        base_avg_vol > 0
        and contraction_vols
        and contraction_vols[-1] <= dry_threshold * base_avg_vol
    )
    result.volume_dry = bool(vols_non_increasing and final_dry)
    if not result.volume_dry:
        result.reject_reason = "volume_not_drying"
        return result

    # Phase 4: proximity to 10-20 EMA during final contraction
    ema10 = ind.ema(closes, 10)
    ema20 = ind.ema(closes, 20)
    last_close = float(closes.iloc[-1])
    prox = float(cfg.get("ema_proximity_pct", 0.05))
    near_ema = (
        abs(last_close - ema10.iloc[-1]) / last_close <= prox
        or abs(last_close - ema20.iloc[-1]) / last_close <= prox
    )
    if not near_ema:
        result.reject_reason = "price_not_near_10_20_ema"
        return result

    # Tight closing pattern: 3-day tight close OR inside bar at the pivot
    tight_days = int(cfg.get("tight_close_days", 3))
    tight_range = float(cfg.get("tight_close_range_pct", 0.03))
    recent = base.tail(tight_days)
    close_range = (recent["close"].max() - recent["close"].min()) / last_close
    inside_bar = (
        len(base) >= 2
        and base["high"].iloc[-1] <= base["high"].iloc[-2]
        and base["low"].iloc[-1] >= base["low"].iloc[-2]
    )
    if close_range > tight_range and not inside_bar:
        result.reject_reason = "no_tight_close"
        return result

    # Pivot = high of the mother candle = highest high of the final contraction
    last_high_swing = pairs[-1][0]
    final_seg_high = float(base["high"].iloc[last_high_swing.idx :].max())
    result.pivot_price = final_seg_high

    # Breakout: close above pivot on expanding volume
    breakout_mult = float(cfg.get("breakout_volume_multiple", 1.5))
    last_vol = float(volumes.iloc[-1])
    result.breakout = bool(
        last_close > result.pivot_price and last_vol >= breakout_mult * base_avg_vol
    )

    result.vcp_pass = True
    return result


def detect_all(
    settings: Settings,
    watchlist_symbols: list[str],
    symbol_frames: dict[str, pd.DataFrame],
    stage2_by_symbol: dict[str, bool],
) -> pd.DataFrame:
    """Run VCP detection across the watchlist; returns a results frame."""
    rows: list[dict] = []
    passes = 0
    for sym in watchlist_symbols:
        df = symbol_frames.get(sym)
        if df is None or df.empty:
            continue
        res = detect_vcp(settings, sym, df, stage2_by_symbol.get(sym, False))
        rows.append(res.to_row())
        if res.vcp_pass:
            passes += 1
    logger.info("VCP: %d/%d watchlist symbols passed", passes, len(watchlist_symbols))
    cols = ["symbol", "vcp_pass", "num_contractions", "depths", "volume_dry",
            "pivot_price", "base_depth", "breakout"]
    return pd.DataFrame(rows, columns=cols)
