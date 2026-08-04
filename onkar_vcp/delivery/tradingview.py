"""TradingView watchlist export (Requirement 16.1).

Produces an import-ready symbol list, e.g. ``NSE:ADANIENT,NSE:TCS,BSE:XYZ``.
Symbols are prefixed with their exchange when configured. The list can be
written to a .txt file and/or returned as an inline string.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..config import Settings
from ..logging_setup import get_logger

logger = get_logger("delivery.tradingview")


def build_symbol_list(
    settings: Settings,
    symbols: list[str],
    exchange_by_symbol: dict[str, str] | None = None,
) -> str:
    """Return a comma-separated TradingView symbol list."""
    prefix = bool(settings.get("delivery", "tradingview_exchange_prefix", default=True))
    exchange_by_symbol = exchange_by_symbol or {}
    parts: list[str] = []
    for sym in symbols:
        ex = exchange_by_symbol.get(sym, "NSE").upper()
        parts.append(f"{ex}:{sym}" if prefix else sym)
    return ",".join(parts)


def export_watchlist_file(
    settings: Settings,
    symbols: list[str],
    out_path: str | Path,
    exchange_by_symbol: dict[str, str] | None = None,
) -> Path:
    """Write the TradingView symbol list to a file and return its path."""
    text = build_symbol_list(settings, symbols, exchange_by_symbol)
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    logger.info("wrote TradingView watchlist (%d symbols) to %s", len(symbols), path)
    return path


def candidates_symbol_list(
    settings: Settings,
    candidates: pd.DataFrame,
    symbol_master: pd.DataFrame,
) -> str:
    """Convenience: build the list from a candidates frame + symbol master."""
    if candidates.empty:
        return ""
    ex_map = (
        symbol_master.set_index("symbol")["exchange"].to_dict()
        if not symbol_master.empty
        else {}
    )
    return build_symbol_list(settings, list(candidates["symbol"]), ex_map)
