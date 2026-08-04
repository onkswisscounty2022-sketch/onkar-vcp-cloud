"""Bhavcopy download and normalization (Stage 0 / data ingestion).

Downloads the official NSE/BSE end-of-day UDiFF bhavcopy for a date, with
retry/backoff, and normalizes it into the canonical ``prices`` schema:
``symbol, exchange, date, open, high, low, close, volume, adj_close``
(Requirements 2.1, 2.2, 2.3, 2.5).

The URL templates and column mappings live in ``settings.yaml`` so the source
can be adjusted without code changes when the exchanges alter their formats.
Because NSE/BSE endpoints occasionally block automated clients, downloads use
browser-like headers and retry with exponential backoff; the caller (backfill
/ daily run) decides how to handle a final failure.

NOTE: The exact URL format and column names MUST be validated from the target
environment (Task 3.1). They are treated as configuration for that reason.
"""

from __future__ import annotations

import datetime as dt
import io
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import requests

from ..config import Settings
from ..logging_setup import get_logger

logger = get_logger("data.ingest")

CANONICAL_COLUMNS = [
    "symbol",
    "exchange",
    "date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "adj_close",
]


class IngestError(RuntimeError):
    """Raised when a bhavcopy cannot be downloaded or parsed."""


@dataclass(frozen=True)
class _SourceCfg:
    exchange: str
    url_template: str
    columns: dict
    equity_instrument: str
    allowed_series: tuple[str, ...] | None


def _source_cfg(settings: Settings, exchange: str) -> _SourceCfg:
    bc = settings.section("bhavcopy")
    ex = exchange.upper()
    if ex == "NSE":
        return _SourceCfg(
            exchange="NSE",
            url_template=bc["nse_url_template"],
            columns=bc["nse_columns"],
            equity_instrument=bc.get("nse_equity_instrument", "STK"),
            allowed_series=tuple(settings.get("data", "nse_allowed_series", default=["EQ", "BE"])),
        )
    if ex == "BSE":
        return _SourceCfg(
            exchange="BSE",
            url_template=bc["bse_url_template"],
            columns=bc["bse_columns"],
            equity_instrument=bc.get("bse_equity_instrument", "STK"),
            allowed_series=None,  # BSE series handling is looser; keep all equities
        )
    raise IngestError(f"unsupported exchange: {exchange}")


def _download(url: str, headers: dict, retries: int, backoff: int) -> bytes:
    """Download raw bytes with exponential backoff retry."""
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, headers=headers, timeout=60)
            if resp.status_code == 200 and resp.content:
                return resp.content
            raise IngestError(f"HTTP {resp.status_code} for {url}")
        except Exception as exc:  # noqa: BLE001 - retryable
            last_exc = exc
            wait = backoff * (2 ** (attempt - 1))
            logger.warning(
                "download attempt %d/%d failed (%s); retrying in %ds",
                attempt,
                retries,
                exc,
                wait,
            )
            if attempt < retries:
                time.sleep(wait)
    raise IngestError(f"failed to download after {retries} attempts: {url}") from last_exc


def _read_csv_maybe_zip(content: bytes) -> pd.DataFrame:
    """Parse CSV bytes that may be plain CSV or a single-entry zip."""
    if content[:2] == b"PK":  # zip magic
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            name = zf.namelist()[0]
            with zf.open(name) as fh:
                return pd.read_csv(fh)
    return pd.read_csv(io.BytesIO(content))


def _normalize(df: pd.DataFrame, cfg: _SourceCfg, target_date: dt.date) -> pd.DataFrame:
    """Map raw bhavcopy columns to the canonical schema and filter to equities."""
    cols = cfg.columns
    missing = [v for v in cols.values() if v not in df.columns]
    if missing:
        raise IngestError(
            f"{cfg.exchange} bhavcopy missing expected columns {missing}; "
            f"present={list(df.columns)[:20]}"
        )

    # Strip whitespace from string headers/values that exchanges pad.
    df = df.rename(columns=str.strip)

    # Filter to equity instruments.
    itype_col = cols["instrument_type"]
    df = df[df[itype_col].astype(str).str.strip() == cfg.equity_instrument]

    # Filter to allowed series (NSE); BSE keeps all equities.
    if cfg.allowed_series:
        series_col = cols["series"]
        df = df[df[series_col].astype(str).str.strip().isin(cfg.allowed_series)]

    out = pd.DataFrame()
    out["symbol"] = df[cols["symbol"]].astype(str).str.strip()
    out["exchange"] = cfg.exchange
    out["date"] = target_date
    out["open"] = pd.to_numeric(df[cols["open"]], errors="coerce")
    out["high"] = pd.to_numeric(df[cols["high"]], errors="coerce")
    out["low"] = pd.to_numeric(df[cols["low"]], errors="coerce")
    out["close"] = pd.to_numeric(df[cols["close"]], errors="coerce")
    out["volume"] = pd.to_numeric(df[cols["volume"]], errors="coerce").fillna(0).astype("int64")
    # Bhavcopy has no adjusted close; use close as adj_close baseline.
    out["adj_close"] = out["close"]

    return out[CANONICAL_COLUMNS].reset_index(drop=True)


def fetch_bhavcopy(
    settings: Settings,
    exchange: str,
    target_date: dt.date,
    use_cache: bool = True,
) -> pd.DataFrame:
    """Download and normalize one exchange's bhavcopy for ``target_date``.

    Returns a DataFrame in the canonical schema. Raises IngestError on failure.
    Caches raw downloads under ``data.cache_dir`` to avoid re-fetching during
    backfill.
    """
    cfg = _source_cfg(settings, exchange)
    yyyymmdd = target_date.strftime("%Y%m%d")
    url = cfg.url_template.format(yyyymmdd=yyyymmdd)
    headers = settings.get("bhavcopy", "request_headers", default={})
    retries = int(settings.get("data", "download_retries", default=4))
    backoff = int(settings.get("data", "download_backoff_seconds", default=5))

    cache_dir = Path(settings.get("data", "cache_dir", default="data_cache"))
    cache_file = cache_dir / f"{cfg.exchange}_{yyyymmdd}.raw"

    content: bytes
    if use_cache and cache_file.exists():
        content = cache_file.read_bytes()
        logger.info("using cached bhavcopy %s", cache_file)
    else:
        content = _download(url, headers, retries, backoff)
        if use_cache:
            cache_dir.mkdir(parents=True, exist_ok=True)
            cache_file.write_bytes(content)

    raw = _read_csv_maybe_zip(content)
    normalized = _normalize(raw, cfg, target_date)
    logger.info(
        "ingested %s %s: %d equity rows", cfg.exchange, yyyymmdd, len(normalized)
    )
    return normalized


def fetch_all_exchanges(
    settings: Settings, target_date: dt.date, use_cache: bool = True
) -> pd.DataFrame:
    """Fetch and concatenate all configured exchanges for a date."""
    frames: list[pd.DataFrame] = []
    for ex in settings.get("data", "exchanges", default=["NSE"]):
        try:
            frames.append(fetch_bhavcopy(settings, ex, target_date, use_cache))
        except IngestError as exc:
            logger.error("ingest failed for %s %s: %s", ex, target_date, exc)
            raise
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=CANONICAL_COLUMNS)
