"""Stage 9 - momentum intelligence engine (Requirement 11).

Computes historical insights over the daily snapshots:
- Emerging Leaders: largest positive rank improvement over N days
- Persistent Leaders: in Top-K for >= M consecutive trading days
- Sector Rotation: strongest sustained sector rank improvement over 30 days
- Industry Rotation: same for industries
- Weakening Leaders: former Top-K with consistent rank+score decline

Implemented in pandas over history frames (read from BigQuery by the wrapper)
so the logic is unit-testable without cloud access. When history is shorter
than a window, insights are marked ``partial``.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import pandas as pd

from ..config import Settings
from ..logging_setup import get_logger
from ..storage.bq import BigQueryStore

logger = get_logger("stages.s09_momentum_intel")


@dataclass
class MomentumIntel:
    emerging: list[dict] = field(default_factory=list)
    persistent: list[dict] = field(default_factory=list)
    sector_rotation: list[dict] = field(default_factory=list)
    industry_rotation: list[dict] = field(default_factory=list)
    weakening: list[dict] = field(default_factory=list)
    partial: bool = False

    def to_frame(self) -> pd.DataFrame:
        rows: list[dict] = []
        for kind, items in (
            ("emerging", self.emerging),
            ("persistent", self.persistent),
            ("sector_rotation", self.sector_rotation),
            ("industry_rotation", self.industry_rotation),
            ("weakening", self.weakening),
        ):
            for it in items:
                rows.append(
                    {
                        "insight_type": kind,
                        "key": it.get("key", ""),
                        "detail": it.get("detail", ""),
                        "value": float(it.get("value", 0.0)),
                        "partial": self.partial,
                    }
                )
        cols = ["insight_type", "key", "detail", "value", "partial"]
        return pd.DataFrame(rows, columns=cols)


def _pivot_rank(history: pd.DataFrame, key_col: str) -> pd.DataFrame:
    """Pivot a history frame to rank matrix: rows=key, cols=scan_date."""
    if history.empty:
        return pd.DataFrame()
    return history.pivot_table(index=key_col, columns="scan_date", values="rank")


def compute_emerging(watchlist_hist: pd.DataFrame, lookback: int, top: int = 10) -> list[dict]:
    mat = _pivot_rank(watchlist_hist, "symbol")
    if mat.empty or mat.shape[1] < 2:
        return []
    dates = sorted(mat.columns)
    today = dates[-1]
    past_idx = max(0, len(dates) - 1 - lookback)
    past = dates[past_idx]
    improvement = mat[past] - mat[today]  # positive = improved (rank got smaller)
    improvement = improvement.dropna().sort_values(ascending=False)
    out = []
    for sym, val in improvement.head(top).items():
        if val <= 0:
            continue
        out.append(
            {
                "key": sym,
                "detail": f"{int(mat.loc[sym, past])}->{int(mat.loc[sym, today])}",
                "value": float(val),
            }
        )
    return out


def compute_persistent(
    watchlist_hist: pd.DataFrame, top_n: int, min_days: int
) -> list[dict]:
    mat = _pivot_rank(watchlist_hist, "symbol")
    if mat.empty:
        return []
    dates = sorted(mat.columns)
    out = []
    for sym in mat.index:
        streak = 0
        for d in reversed(dates):  # count back from most recent
            r = mat.loc[sym, d]
            if pd.notna(r) and r <= top_n:
                streak += 1
            else:
                break
        if streak >= min_days:
            out.append({"key": sym, "detail": f"{streak}d in Top{top_n}", "value": float(streak)})
    out.sort(key=lambda x: x["value"], reverse=True)
    return out


def _rotation(history: pd.DataFrame, key_col: str, lookback: int, top: int = 5) -> list[dict]:
    """Rank improvement via slope of rank over the lookback window."""
    mat = _pivot_rank(history, key_col)
    if mat.empty or mat.shape[1] < 2:
        return []
    dates = sorted(mat.columns)[-lookback:]
    mat = mat[dates]
    out = []
    for key in mat.index:
        series = mat.loc[key].dropna()
        if len(series) < 2:
            continue
        x = range(len(series))
        # slope via simple linear fit; negative slope = rank improving
        slope = _slope(list(x), series.tolist())
        improvement = -slope  # positive means improving
        out.append(
            {
                "key": key,
                "detail": f"{int(series.iloc[0])}->{int(series.iloc[-1])}",
                "value": float(improvement),
            }
        )
    out.sort(key=lambda r: r["value"], reverse=True)
    return [r for r in out if r["value"] > 0][:top]


def compute_weakening(watchlist_hist: pd.DataFrame, lookback: int, top_n: int = 10) -> list[dict]:
    mat = _pivot_rank(watchlist_hist, "symbol")
    if mat.empty or mat.shape[1] < 2:
        return []
    dates = sorted(mat.columns)
    today = dates[-1]
    past = dates[max(0, len(dates) - 1 - lookback)]
    decline = mat[today] - mat[past]  # positive = rank worsened
    out = []
    for sym, val in decline.dropna().sort_values(ascending=False).items():
        was_leader = pd.notna(mat.loc[sym, past]) and mat.loc[sym, past] <= top_n
        if was_leader and val > 0:
            out.append(
                {
                    "key": sym,
                    "detail": f"{int(mat.loc[sym, past])}->{int(mat.loc[sym, today])}",
                    "value": float(val),
                }
            )
    return out


def _slope(x: list[float], y: list[float]) -> float:
    n = len(x)
    if n < 2:
        return 0.0
    mean_x = sum(x) / n
    mean_y = sum(y) / n
    num = sum((xi - mean_x) * (yi - mean_y) for xi, yi in zip(x, y))
    den = sum((xi - mean_x) ** 2 for xi in x)
    return num / den if den else 0.0


def compute_momentum(
    settings: Settings,
    watchlist_hist: pd.DataFrame,
    sector_hist: pd.DataFrame,
    industry_hist: pd.DataFrame,
) -> MomentumIntel:
    mi = settings.section("momentum_intel")
    emerging_lb = int(mi.get("emerging_lookback", 10))
    persistent_top = int(mi.get("persistent_top_n", 10))
    persistent_min = int(mi.get("persistent_min_days", 15))
    rotation_lb = int(mi.get("rotation_lookback", 30))
    weakening_lb = int(mi.get("weakening_lookback", 10))

    distinct_days = watchlist_hist["scan_date"].nunique() if not watchlist_hist.empty else 0
    partial = distinct_days < max(emerging_lb, persistent_min, rotation_lb) + 1

    result = MomentumIntel(
        emerging=compute_emerging(watchlist_hist, emerging_lb),
        persistent=compute_persistent(watchlist_hist, persistent_top, persistent_min),
        sector_rotation=_rotation(sector_hist, "sector", rotation_lb),
        industry_rotation=_rotation(industry_hist, "industry", rotation_lb),
        weakening=compute_weakening(watchlist_hist, weakening_lb),
        partial=partial,
    )
    if partial:
        logger.warning("momentum intel partial: only %d distinct days of history", distinct_days)
    logger.info(
        "momentum: %d emerging, %d persistent, %d sector, %d industry, %d weakening",
        len(result.emerging), len(result.persistent), len(result.sector_rotation),
        len(result.industry_rotation), len(result.weakening),
    )
    return result


def load_and_compute(
    settings: Settings, store: BigQueryStore, scan_date: dt.date
) -> MomentumIntel:
    """Wrapper that reads history from BigQuery then computes momentum intel."""
    mi = settings.section("momentum_intel")
    max_lb = max(
        int(mi.get("rotation_lookback", 30)),
        int(mi.get("persistent_min_days", 15)),
        int(mi.get("emerging_lookback", 10)),
    )
    start = scan_date - dt.timedelta(days=int(max_lb * 2) + 10)  # calendar buffer
    wl = store.read_range("strategy1_watchlist", start, scan_date)
    sec = store.read_range("sector_history", start, scan_date)
    ind = store.read_range("industry_history", start, scan_date)
    return compute_momentum(settings, wl, sec, ind)
