"""Tests for configuration loading and validation (Task 1)."""

from __future__ import annotations

import datetime as dt

import pytest

from onkar_vcp.config import (
    ConfigError,
    HolidayCalendar,
    load_holidays,
    load_settings,
)


def test_load_settings_defaults():
    settings = load_settings()
    assert settings.bq_dataset == "onkar_vcp"
    assert settings.top_n == 100
    assert settings.run_hour_ist == 20
    # weights must be present and sum to 100
    assert settings.weights is not None
    assert round(settings.weights.total(), 6) == 100.0
    assert settings.weights.stage2_trend == 30


def test_settings_nested_get():
    settings = load_settings()
    assert settings.get("vcp", "min_contractions") == 2
    assert settings.get("benchmarks", "relative_strength_index") == "NIFTY500"
    assert settings.get("does", "not", "exist", default="fallback") == "fallback"


def test_load_settings_bad_weights(tmp_path):
    bad = tmp_path / "settings.yaml"
    bad.write_text(
        """
project:
  gcp_project_id: x
  bq_dataset: onkar_vcp
run: {}
watchlist:
  top_n: 100
scoring:
  weights:
    stage2_trend: 10
    relative_strength: 10
    momentum: 10
    near_52w_high: 10
    liquidity: 10
    volume: 10
""",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError):
        load_settings(bad)


def test_load_holidays_and_trading_day():
    cal = load_holidays()
    assert isinstance(cal, HolidayCalendar)
    # Republic Day 2026 is a configured holiday
    assert not cal.is_trading_day(dt.date(2026, 1, 26))


def test_weekends_are_not_trading_days():
    cal = HolidayCalendar(holidays=frozenset(), skip_weekends=True)
    # 2026-07-04 is a Saturday
    assert not cal.is_trading_day(dt.date(2026, 7, 4))
    # 2026-07-01 is a Wednesday
    assert cal.is_trading_day(dt.date(2026, 7, 1))
