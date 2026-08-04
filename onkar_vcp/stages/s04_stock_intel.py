"""Stage 4 - stock intelligence (Requirement 6).

Assembles per-watchlist-stock detail rows: sector, industry, score, rank, EMA
stack, ROC, Stage-2 flag, 52-week high, and RS. Sector/industry come from the
symbol master (Unknown when unresolved).
"""

from __future__ import annotations

import pandas as pd

from ..logging_setup import get_logger

logger = get_logger("stages.s04_stock_intel")

STOCK_DETAIL_COLUMNS = [
    "symbol", "sector", "industry", "score", "rank",
    "ema10", "ema20", "ema50", "ema200", "roc30", "roc60",
    "stage2", "high_52w", "rs",
]


def build_stock_details(
    watchlist: pd.DataFrame,
    features: pd.DataFrame,
    symbol_master: pd.DataFrame,
) -> pd.DataFrame:
    """Return the stock-details frame for the watchlist symbols."""
    if watchlist.empty:
        return pd.DataFrame(columns=STOCK_DETAIL_COLUMNS)

    sym_meta = symbol_master.set_index("symbol")[["sector", "industry"]]
    rows: list[dict] = []
    missing_feat_count = 0
    for sym, wrow in watchlist.iterrows():
        feat = features.loc[sym] if sym in features.index else None
        if feat is None:
            missing_feat_count += 1
        sector, industry = ("Unknown", "Unknown")
        if sym in sym_meta.index:
            sector = sym_meta.loc[sym, "sector"]
            industry = sym_meta.loc[sym, "industry"]
        # Bug fix: if features missing for this symbol, carry forward stage2=None
        # so s11 treats it as unknown rather than silently False-failing the gate.
        stage2_val = bool(feat["stage2"]) if feat is not None else None
        rows.append(
            {
                "symbol": sym,
                "sector": sector,
                "industry": industry,
                "score": float(wrow["score"]),
                "rank": int(wrow["rank"]),
                "ema10": _f(feat, "ema10"),
                "ema20": _f(feat, "ema20"),
                "ema50": _f(feat, "ema50"),
                "ema200": _f(feat, "ema200"),
                "roc30": _f(feat, "roc30"),
                "roc60": _f(feat, "roc60"),
                "stage2": stage2_val,
                "high_52w": _f(feat, "high_52w"),
                "rs": _f(feat, "rs"),
            }
        )
    if missing_feat_count:
        logger.warning(
            "%d watchlist symbols had no feature data — stage2 set to None for those",
            missing_feat_count,
        )
    details = pd.DataFrame(rows, columns=STOCK_DETAIL_COLUMNS)
    logger.info("stock details built for %d symbols", len(details))
    return details


def _f(feat: pd.Series | None, col: str) -> float:
    if feat is None or col not in feat or pd.isna(feat[col]):
        return float("nan")
    return float(feat[col])
