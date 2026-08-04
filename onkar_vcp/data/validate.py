"""Price data validation and quarantine (Requirement 2.7).

Splits an ingested canonical price frame into ``clean`` and ``quarantined``
rows. A row is quarantined if it fails any structural check:
- missing OHLC (NaN in open/high/low/close)
- negative volume
- non-positive prices
- inconsistent OHLC (high < low, or high/low not bounding open/close)

Quarantined rows are returned (not dropped silently) and the reasons are logged
so data-quality issues are auditable.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ..logging_setup import get_logger

logger = get_logger("data.validate")

_OHLC = ["open", "high", "low", "close"]


@dataclass
class ValidationResult:
    clean: pd.DataFrame
    quarantined: pd.DataFrame

    @property
    def n_clean(self) -> int:
        return len(self.clean)

    @property
    def n_quarantined(self) -> int:
        return len(self.quarantined)


def validate_prices(df: pd.DataFrame) -> ValidationResult:
    """Validate a canonical price frame, returning clean and quarantined rows."""
    if df.empty:
        return ValidationResult(clean=df.copy(), quarantined=df.copy())

    work = df.copy()

    missing_ohlc = work[_OHLC].isna().any(axis=1)
    nonpositive_price = (work[_OHLC] <= 0).any(axis=1)
    negative_volume = work["volume"] < 0
    high_lt_low = work["high"] < work["low"]
    # high must be the max and low the min of the bar
    bad_bounds = (
        (work["high"] < work[["open", "close"]].max(axis=1))
        | (work["low"] > work[["open", "close"]].min(axis=1))
    )

    checks = {
        "missing_ohlc": missing_ohlc.fillna(True),
        "nonpositive_price": nonpositive_price.fillna(True),
        "negative_volume": negative_volume.fillna(False),
        "high_lt_low": high_lt_low.fillna(False),
        "bad_bounds": (bad_bounds & ~missing_ohlc).fillna(False),
    }

    reasons: list[list[str]] = [[] for _ in range(len(work))]
    positions = {idx: i for i, idx in enumerate(work.index)}
    for label, mask in checks.items():
        for idx in work.index[mask.to_numpy()]:
            reasons[positions[idx]].append(label)

    reason = pd.Series([",".join(r) for r in reasons], index=work.index, dtype="object")

    bad_mask = reason.str.len() > 0
    clean = work[~bad_mask].reset_index(drop=True)
    quarantined = work[bad_mask].copy()
    quarantined["quarantine_reason"] = reason[bad_mask].values

    if len(quarantined):
        counts = (
            quarantined["quarantine_reason"].str.split(",").explode().value_counts().to_dict()
        )
        logger.warning(
            "quarantined %d/%d rows: %s", len(quarantined), len(work), counts
        )
    else:
        logger.info("validation clean: %d rows", len(clean))

    return ValidationResult(clean=clean, quarantined=quarantined)
