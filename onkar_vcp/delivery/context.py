"""Shared report context passed to the Gmail/Discord renderers."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import pandas as pd

from ..stages.s09_momentum_intel import MomentumIntel


@dataclass
class ReportContext:
    scan_date: dt.date
    regime: str
    universe_size: int
    watchlist_size: int
    sector_agg: pd.DataFrame
    industry_agg: pd.DataFrame
    stock_details: pd.DataFrame
    candidates: pd.DataFrame               # confidence-rated, risk-sized — CORE OUTPUT
    momentum: MomentumIntel
    tradingview_list: str                  # always full 100 watchlist
    portfolio_exposure: float = 0.0
    disclaimer: str = ""
    top_focus_n: int = 5
    top_sectors_n: int = 3
    top_industries_n: int = 5
    entry_failures: dict = field(default_factory=dict)   # symbol -> first failing gate
    # Tier 1: passed all gates except VCP — base forming, watch closely
    candidates_in_making: pd.DataFrame = field(default_factory=pd.DataFrame)
    # Tier 2: passed VCP but failed one other gate — pattern ready, context not aligned
    vcp_watch: pd.DataFrame = field(default_factory=pd.DataFrame)
    generated_ts: dt.datetime = field(default_factory=dt.datetime.now)
