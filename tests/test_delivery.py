"""Tests for delivery: TradingView export and report renderers (Task 16)."""

from __future__ import annotations

import datetime as dt

import pandas as pd

from onkar_vcp.config import load_settings
from onkar_vcp.delivery.context import ReportContext
from onkar_vcp.delivery.report_html import render_gmail_html
from onkar_vcp.delivery.report_text import render_discord
from onkar_vcp.delivery.tradingview import build_symbol_list
from onkar_vcp.stages.s09_momentum_intel import MomentumIntel


def test_tradingview_list_prefixes():
    settings = load_settings()
    out = build_symbol_list(settings, ["ADANIENT", "XYZ"], {"XYZ": "BSE"})
    assert out == "NSE:ADANIENT,BSE:XYZ"


def _ctx():
    settings = load_settings()
    sector = pd.DataFrame(
        [{"rank": 1, "sector": "Financial Services", "power": 207.03, "avg_score": 74.67, "stock_count": 15}]
    )
    industry = pd.DataFrame(
        [{"rank": 1, "industry": "Banks - Regional", "sector": "Financial Services",
          "power": 175.25, "avg_score": 76.11, "stock_count": 9}]
    )
    stock_details = pd.DataFrame(
        [{"symbol": "FEDERALBNK", "sector": "Financial Services",
          "industry": "Banks - Regional", "score": 95.0, "rank": 1}]
    )
    candidates = pd.DataFrame(
        [{"symbol": "FEDERALBNK", "confidence": 96.0, "entry": 100.0, "stop": 96.0,
          "risk_per_share": 4.0, "position_size": 5000, "sector_rank": 1,
          "industry_rank": 1, "score": 95.0, "breakout": True,
          "reasons": ["Stage 2", "VCP complete", "At pivot"]}]
    )
    ctx = ReportContext(
        scan_date=dt.date(2026, 6, 30),
        regime="Recovery",
        universe_size=412,
        watchlist_size=100,
        sector_agg=sector,
        industry_agg=industry,
        stock_details=stock_details,
        candidates=candidates,
        momentum=MomentumIntel(emerging=[{"key": "FEDERALBNK", "detail": "18->1"}]),
        tradingview_list="NSE:FEDERALBNK",
        portfolio_exposure=500000.0,
        disclaimer="Not investment advice.",
    )
    return settings, ctx


def test_discord_render_contains_sections():
    _, ctx = _ctx()
    text = render_discord(ctx)
    assert "ONKAR VCP MOMENTUM DASHBOARD" in text
    assert "RECOVERY" in text
    assert "Universe : **412**" in text
    assert "Watchlist : **100**" in text
    assert "TRADE CANDIDATES" in text
    assert "FEDERALBNK" in text
    assert "NSE:FEDERALBNK" in text
    assert "EMERGING LEADERS" in text


def test_gmail_render_distinct_sizes_and_disclaimer():
    _, ctx = _ctx()
    html = render_gmail_html(ctx)
    assert "Watchlist Size : <b>100</b>" in html
    assert "Universe Size : <b>412</b>" in html
    assert "Trade Candidates" in html
    assert "Not investment advice." in html
    assert "TradingView" in html
