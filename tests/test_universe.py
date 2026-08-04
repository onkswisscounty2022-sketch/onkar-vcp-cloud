"""Tests for universe construction (Task 3.3, Requirements 2.6, 3.4, 6.2)."""

from __future__ import annotations

import datetime as dt

import pandas as pd

from onkar_vcp.config import load_settings
from onkar_vcp.data.universe import build_symbol_master


def _price(symbol, exchange):
    return {
        "symbol": symbol,
        "exchange": exchange,
        "date": dt.date(2026, 6, 30),
        "open": 100.0,
        "high": 110.0,
        "low": 95.0,
        "close": 105.0,
        "volume": 1000,
        "adj_close": 105.0,
    }


def test_nse_bse_dedup_prefers_nse():
    settings = load_settings()
    prices = pd.DataFrame(
        [_price("ADANIENT", "NSE"), _price("ADANIENT", "BSE"), _price("ONLYBSE", "BSE")]
    )
    master = build_symbol_master(settings, prices)
    adani = master[master["symbol"] == "ADANIENT"]
    assert len(adani) == 1
    assert adani.iloc[0]["exchange"] == "NSE"
    # BSE-only symbol retained
    assert "ONLYBSE" in set(master["symbol"])


def test_keyword_exclusion_removes_etfs():
    settings = load_settings()
    prices = pd.DataFrame(
        [_price("NIFTYBEES", "NSE"), _price("ADANIENT", "NSE")]
    )
    master = build_symbol_master(settings, prices)
    assert "NIFTYBEES" not in set(master["symbol"])
    assert "ADANIENT" in set(master["symbol"])


def test_sector_industry_attached_and_unknown():
    settings = load_settings()
    prices = pd.DataFrame(
        [_price("ADANIENT", "NSE"), _price("NOTINMAP", "NSE")]
    )
    master = build_symbol_master(settings, prices)
    adani = master[master["symbol"] == "ADANIENT"].iloc[0]
    assert adani["sector"] == "Energy"
    notin = master[master["symbol"] == "NOTINMAP"].iloc[0]
    assert notin["sector"] == "Unknown"
    assert notin["industry"] == "Unknown"


def test_empty_prices_returns_empty_master():
    settings = load_settings()
    master = build_symbol_master(settings, pd.DataFrame())
    assert master.empty
