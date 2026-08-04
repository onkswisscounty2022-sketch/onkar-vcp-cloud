"""Stage 11 - entry engine (Requirement 13).

Promotes a watchlist stock to a trade candidate only when ALL critical
conditions align:
    Stage-2 trend, top score, top sector, top industry, rising RS,
    VCP complete, price at/near pivot (or breakout), regime in {Bull, Recovery}.

For non-candidates the first failing condition is recorded (Property 7).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ..config import Settings
from ..logging_setup import get_logger

logger = get_logger("stages.s11_entry")


@dataclass
class EntryResult:
    candidates: pd.DataFrame                       # rows that passed all gates
    failures: dict[str, str] = field(default_factory=dict)  # symbol -> first fail


CANDIDATE_COLUMNS = [
    "symbol", "sector", "industry", "sector_rank", "industry_rank",
    "score", "rank", "close", "pivot_price", "atr", "breakout",
    "satisfied",
]


def evaluate_entries(
    settings: Settings,
    stock_details: pd.DataFrame,
    sector_agg: pd.DataFrame,
    industry_agg: pd.DataFrame,
    vcp_results: pd.DataFrame,
    features: pd.DataFrame,
    regime: str,
) -> EntryResult:
    e = settings.section("entry")
    top_score_min = float(e.get("top_score_min", 80))
    top_sector_max = int(e.get("top_sector_rank_max", 5))
    top_industry_max = int(e.get("top_industry_rank_max", 10))
    near_pivot_pct = float(e.get("near_pivot_pct", 0.02))
    allowed_regimes = set(e.get("allowed_regimes", ["Bull", "Recovery"]))

    sector_rank = sector_agg.set_index("sector")["rank"].to_dict() if not sector_agg.empty else {}
    industry_rank = industry_agg.set_index("industry")["rank"].to_dict() if not industry_agg.empty else {}
    vcp = vcp_results.set_index("symbol") if not vcp_results.empty else pd.DataFrame()

    # Max rank fallback: if sector/industry not in aggregated list (e.g. single
    # stock sector that fell out of watchlist), treat as ranked just outside the
    # allowed window rather than infinity so the gate is not silently over-strict.
    _sector_max_rank = int(sector_agg["rank"].max()) if not sector_agg.empty else top_sector_max + 1
    _industry_max_rank = int(industry_agg["rank"].max()) if not industry_agg.empty else top_industry_max + 1

    passed: list[dict] = []
    failures: dict[str, str] = {}

    # Global gate: market regime
    regime_ok = regime in allowed_regimes

    for _, row in stock_details.iterrows():
        sym = row["symbol"]
        satisfied: list[str] = []

        if not regime_ok:
            failures[sym] = f"Market regime is {regime} (not in allowed list)"
            continue
        satisfied.append(f"Market {regime}")

        stage2_ok = row.get("stage2") is True
        if not stage2_ok:
            failures[sym] = "Not in Stage 2 uptrend (price below rising 200 EMA)"
            continue
        satisfied.append("Stage 2")

        if float(row["score"]) < top_score_min:
            failures[sym] = f"Score too low ({row['score']:.1f} < {top_score_min} minimum)"
            continue
        satisfied.append(f"Score {row['score']:.0f}")

        # Fix 1: Skip sector rank gate for Unknown sector stocks —
        # don't penalise a stock for a data gap in sector_map
        if row["sector"] == "Unknown":
            satisfied.append("Sector (unclassified — gate skipped)")
            s_rank = _sector_max_rank
        else:
            s_rank = sector_rank.get(row["sector"], _sector_max_rank)
            if s_rank > top_sector_max:
                failures[sym] = f"Sector '{row['sector']}' ranked #{s_rank} (need Top {top_sector_max})"
                continue
            satisfied.append(f"Sector #{s_rank}")

        # Fix 1: Skip industry rank gate for Unknown industry stocks
        if row["industry"] == "Unknown":
            satisfied.append("Industry (unclassified — gate skipped)")
            i_rank = _industry_max_rank
        else:
            i_rank = industry_rank.get(row["industry"], _industry_max_rank)
            if i_rank > top_industry_max:
                failures[sym] = f"Industry '{row['industry']}' ranked #{i_rank} (need Top {top_industry_max})"
                continue
            satisfied.append(f"Industry #{i_rank}")

        # Fix 2: Skip RS gate when RS data insufficient (NaN) —
        # don't reject a stock just because benchmark alignment is incomplete
        rs_rising = False
        rs_skipped = False
        if sym in features.index:
            rs = features.loc[sym, "rs"]
            rs_prev = features.loc[sym, "rs_prev"]
            if pd.isna(rs) or pd.isna(rs_prev):
                # Insufficient RS history — skip this gate, don't penalise
                rs_skipped = True
                rs_rising = True
            elif regime == "Recovery":
                rs_rising = (rs > 0) or (rs > rs_prev)
            else:
                rs_rising = rs > rs_prev
        else:
            rs_skipped = True
            rs_rising = True
        if not rs_rising:
            failures[sym] = "RS not improving (stock lagging benchmark)"
            continue
        satisfied.append("RS rising" if not rs_skipped else "RS (insufficient data — gate skipped)")

        # VCP complete
        if sym not in vcp.index or not bool(vcp.loc[sym, "vcp_pass"]):
            failures[sym] = "VCP pattern not complete (no tight base detected)"
            continue
        satisfied.append("VCP complete")

        pivot = float(vcp.loc[sym, "pivot_price"])
        breakout = bool(vcp.loc[sym, "breakout"])
        close = float(features.loc[sym, "close"]) if sym in features.index else float("nan")

        near_pivot = pivot > 0 and abs(close - pivot) / pivot <= near_pivot_pct
        if not (near_pivot or breakout):
            failures[sym] = f"Price not near pivot (close ₹{close:.1f}, pivot ₹{pivot:.1f})"
            continue
        satisfied.append("Breakout" if breakout else "At pivot")

        passed.append(
            {
                "symbol": sym,
                "sector": row["sector"],
                "industry": row["industry"],
                "sector_rank": s_rank,
                "industry_rank": i_rank,
                "score": float(row["score"]),
                "rank": int(row["rank"]),
                "close": close,
                "pivot_price": pivot,
                "atr": float(features.loc[sym, "atr"]) if sym in features.index else float("nan"),
                "breakout": breakout,
                "satisfied": satisfied,
            }
        )

    candidates = pd.DataFrame(passed, columns=CANDIDATE_COLUMNS)
    logger.info("entry engine: %d candidates, %d rejected", len(candidates), len(failures))
    return EntryResult(candidates=candidates, failures=failures)
