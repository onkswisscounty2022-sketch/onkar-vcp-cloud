"""Configuration loading and validation.

Loads ``config/settings.yaml`` and ``config/holidays.yaml`` into typed,
validated objects. All tunable values in the system flow from here so that no
thresholds are hardcoded in stage logic (Requirement 17.1).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# Resolve config directory relative to the repo root (parent of this package).
_REPO_ROOT = Path(__file__).resolve().parent.parent
_CONFIG_DIR = _REPO_ROOT / "config"


class ConfigError(ValueError):
    """Raised when configuration is missing required values or is invalid."""


def _require(mapping: dict[str, Any], key: str, ctx: str) -> Any:
    if key not in mapping:
        raise ConfigError(f"Missing required config key '{key}' in {ctx}")
    return mapping[key]


@dataclass(frozen=True)
class ScoringWeights:
    stage2_trend: float
    relative_strength: float
    momentum: float
    near_52w_high: float
    liquidity: float
    volume: float

    def total(self) -> float:
        return (
            self.stage2_trend
            + self.relative_strength
            + self.momentum
            + self.near_52w_high
            + self.liquidity
            + self.volume
        )


@dataclass(frozen=True)
class Settings:
    """Fully parsed and validated application settings."""

    raw: dict[str, Any] = field(repr=False)

    # Convenience typed accessors for the values used most often.
    gcp_project_id: str = ""
    bq_dataset: str = ""
    bq_location: str = ""
    timezone: str = "Asia/Kolkata"
    run_hour_ist: int = 20
    run_minute_ist: int = 0
    top_n: int = 100
    weights: ScoringWeights | None = None

    def section(self, name: str) -> dict[str, Any]:
        """Return a top-level config section, raising if it is absent."""
        return _require(self.raw, name, "settings.yaml")

    def get(self, *path: str, default: Any = None) -> Any:
        """Safely walk a nested path, e.g. ``get('vcp', 'min_contractions')``."""
        node: Any = self.raw
        for key in path:
            if not isinstance(node, dict) or key not in node:
                return default
            node = node[key]
        return node


def load_settings(path: str | Path | None = None) -> Settings:
    """Load and validate settings from YAML.

    Args:
        path: optional explicit path to settings.yaml; defaults to
            ``config/settings.yaml`` at the repo root.
    """
    settings_path = Path(path) if path else _CONFIG_DIR / "settings.yaml"
    if not settings_path.exists():
        raise ConfigError(f"settings file not found: {settings_path}")

    with settings_path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}

    if not isinstance(raw, dict):
        raise ConfigError("settings.yaml must parse to a mapping")

    project = _require(raw, "project", "settings.yaml")
    run = _require(raw, "run", "settings.yaml")
    scoring = _require(raw, "scoring", "settings.yaml")
    watchlist = _require(raw, "watchlist", "settings.yaml")

    weights_raw = _require(scoring, "weights", "scoring")
    weights = ScoringWeights(
        stage2_trend=float(_require(weights_raw, "stage2_trend", "weights")),
        relative_strength=float(_require(weights_raw, "relative_strength", "weights")),
        momentum=float(_require(weights_raw, "momentum", "weights")),
        near_52w_high=float(_require(weights_raw, "near_52w_high", "weights")),
        liquidity=float(_require(weights_raw, "liquidity", "weights")),
        volume=float(_require(weights_raw, "volume", "weights")),
    )
    if round(weights.total(), 6) != 100.0:
        raise ConfigError(
            f"scoring weights must sum to 100, got {weights.total()}"
        )

    return Settings(
        raw=raw,
        gcp_project_id=str(_require(project, "gcp_project_id", "project")),
        bq_dataset=str(_require(project, "bq_dataset", "project")),
        bq_location=str(project.get("bq_location", "asia-south1")),
        timezone=str(project.get("timezone", "Asia/Kolkata")),
        run_hour_ist=int(run.get("run_hour_ist", 20)),
        run_minute_ist=int(run.get("run_minute_ist", 0)),
        top_n=int(_require(watchlist, "top_n", "watchlist")),
        weights=weights,
    )


@dataclass(frozen=True)
class HolidayCalendar:
    """Trading holiday calendar plus weekend rules."""

    holidays: frozenset[dt.date]
    skip_weekends: bool = True

    def is_trading_day(self, day: dt.date) -> bool:
        if self.skip_weekends and day.weekday() >= 5:  # 5=Sat, 6=Sun
            return False
        return day not in self.holidays


def load_holidays(
    path: str | Path | None = None, skip_weekends: bool = True
) -> HolidayCalendar:
    """Load trading holidays from YAML into a HolidayCalendar."""
    holidays_path = Path(path) if path else _CONFIG_DIR / "holidays.yaml"
    if not holidays_path.exists():
        raise ConfigError(f"holidays file not found: {holidays_path}")

    with holidays_path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}

    parsed: set[dt.date] = set()
    for _year, dates in (raw.get("holidays") or {}).items():
        for iso in dates or []:
            try:
                parsed.add(dt.date.fromisoformat(str(iso)))
            except ValueError as exc:
                raise ConfigError(f"invalid holiday date '{iso}': {exc}") from exc

    return HolidayCalendar(holidays=frozenset(parsed), skip_weekends=skip_weekends)
