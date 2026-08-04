"""Pipeline orchestrator - runs Stages 1-14 in order (Requirement 1).

Responsibilities:
- resolve the target trading day (skip weekends/holidays)
- ingest the day's bhavcopy into prices
- run Stages 1-7, then persist core snapshots ONLY after they succeed
  (fail-safe history, Property 9)
- run Stages 9-13 (momentum, VCP, entry, risk, confidence)
- persist analysis snapshots and deliver reports (Stage 14)
- record a run_log row and send a failure alert if the run fails
"""

from __future__ import annotations

import datetime as dt
import uuid

import pandas as pd

from .config import HolidayCalendar, Settings, load_holidays, load_settings
from .env_tag import SOURCE_TAG
from .data.ingest import fetch_all_exchanges
from .data.universe import build_symbol_master
from .data.validate import validate_prices
from .delivery import discord as discord_delivery
from .delivery import gmail as gmail_delivery
from .delivery.context import ReportContext
from .delivery.report_html import render_gmail_html
from .delivery.report_text import render_discord
from .delivery.tradingview import candidates_symbol_list, export_watchlist_file
from .features import compute_features, split_by_symbol
from .logging_setup import configure_logging, get_logger, stage_timer
from .stages import s09_momentum_intel as momentum_stage
from .stages.s01_filter import filter_universe
from .stages.s02_score import score_universe
from .stages.s03_watchlist import build_watchlist
from .stages.s04_stock_intel import build_stock_details
from .stages.s05_sector_intel import aggregate_sectors
from .stages.s06_industry_intel import aggregate_industries
from .stages.s07_market_regime import classify_regime
from .stages.s08_persist import persist_analysis_snapshots, persist_core_snapshots
from .stages.s10_vcp import detect_all
from .stages.s11_entry import evaluate_entries
from .stages.s12_risk import compute_risk
from .stages.s13_confidence import rate_confidence
from .storage.bq import BigQueryStore

logger = get_logger("pipeline")

_TRADE_CANDIDATE_COLS = [
    "symbol", "confidence", "entry", "stop", "risk_per_share",
    "position_size", "capital_alloc", "reasons",
]


def resolve_target_date(
    calendar: HolidayCalendar, requested: dt.date | None
) -> dt.date | None:
    """Return the target trading day, or None if the requested day is closed."""
    if requested is not None:
        return requested if calendar.is_trading_day(requested) else None
    # default: most recent trading day up to today
    day = dt.date.today()
    for _ in range(10):
        if calendar.is_trading_day(day):
            return day
        day -= dt.timedelta(days=1)
    return None


def _benchmark_series(
    settings: Settings, prices: pd.DataFrame, symbol: str
) -> pd.Series:
    """Return a benchmark close series indexed by datetime, deduplicated."""
    sub = prices[prices["symbol"].astype(str).str.upper() == symbol.upper()]
    if not sub.empty:
        s = sub.sort_values("date").drop_duplicates("date").set_index("date")["close"].astype(float)
        s.index = pd.to_datetime(s.index)
        return s
    # Equal-weight proxy: mean close across all symbols per date, deduplicated
    logger.warning("benchmark %s absent; using equal-weight proxy", symbol)
    proxy = (
        prices.groupby("date")["close"]
        .mean()
        .astype(float)
        .reset_index()
        .drop_duplicates("date")
        .set_index("date")["close"]
    )
    proxy.index = pd.to_datetime(proxy.index)
    return proxy.sort_index()


def run_pipeline(
    requested_date: dt.date | None = None,
    settings: Settings | None = None,
    store: BigQueryStore | None = None,
) -> dict:
    settings = settings or load_settings()
    configure_logging(settings.get("logging", "level", default="INFO"))
    calendar = load_holidays(
        skip_weekends=bool(settings.get("run", "skip_on_weekends", default=True))
    )

    target = resolve_target_date(calendar, requested_date)
    run_id = uuid.uuid4().hex[:12]
    started = dt.datetime.now(dt.timezone.utc)

    if target is None:
        logger.info("no trading day to process (holiday/weekend); skipping")
        return {"status": "skipped", "run_id": run_id}

    if store is None:
        store = BigQueryStore(
            project_id=settings.gcp_project_id,
            dataset=settings.bq_dataset,
            location=settings.bq_location,
        )
    store.ensure_dataset()
    store.ensure_tables()

    summary = {
        "run_id": run_id,
        "target_date": target.isoformat(),
        "status": "started",
        "qualified_count": 0,
        "watchlist_count": 0,
        "candidate_count": 0,
    }

    try:
        # --- ingest today's data ---
        with stage_timer(logger, "ingest") as m:
            daily = fetch_all_exchanges(settings, target, use_cache=True)
            clean = validate_prices(daily).clean
            store.write_snapshot("prices", clean, target)
            m["rows"] = len(clean)

        # --- load history window for indicators ---
        hist_days = int(settings.get("data", "history_calendar_days", default=420))
        hist_start = target - dt.timedelta(days=hist_days)
        prices = store.read_range("prices", hist_start, target)
        symbol_frames = split_by_symbol(prices)

        rs_sym = settings.get("benchmarks", "relative_strength_index", default="NIFTY500")
        regime_sym = settings.get("benchmarks", "regime_index", default="NIFTY50")
        rs_bench = _benchmark_series(settings, prices, rs_sym)
        regime_bench = _benchmark_series(settings, prices, regime_sym)

        with stage_timer(logger, "features"):
            features = compute_features(settings, symbol_frames, rs_bench)

        latest = prices[prices["date"] == prices["date"].max()]
        master = build_symbol_master(settings, latest)

        # --- Stage 1 ---
        with stage_timer(logger, "s1_filter") as m:
            filt = filter_universe(settings, master, features)
            m["qualified"] = filt.qualified_count
        summary["qualified_count"] = filt.qualified_count

        # --- Stage 2 ---
        with stage_timer(logger, "s2_score"):
            scored = score_universe(settings, features, filt.qualified)

        # --- Stage 3 ---
        with stage_timer(logger, "s3_watchlist") as m:
            wl = build_watchlist(settings, scored)
            m["watchlist"] = wl.watchlist_size
        summary["watchlist_count"] = wl.watchlist_size
        watchlist_symbols = list(wl.watchlist.index)

        # --- Stage 4-6 ---
        with stage_timer(logger, "s4_6_intel"):
            details = build_stock_details(wl.watchlist, features, master)
            sector_agg = aggregate_sectors(settings, details)
            industry_agg = aggregate_industries(settings, details)

        # --- Stage 7 ---
        with stage_timer(logger, "s7_regime"):
            regime = classify_regime(settings, regime_bench, features, filt.qualified)

        # --- Stage 8: persist core (only after 1-7 succeed) ---
        regime_row = {
            "regime": regime.regime,
            "breadth_pct": regime.breadth_pct,
            "index_trend": regime.index_trend,
        }
        with stage_timer(logger, "s8_persist_core"):
            persist_core_snapshots(
                store, target, wl.watchlist, details, sector_agg, industry_agg, regime_row
            )

        # --- Stage 9: momentum intel (reads history incl. today) ---
        with stage_timer(logger, "s9_momentum"):
            momentum = momentum_stage.load_and_compute(settings, store, target)

        # --- Stage 10: VCP ---
        with stage_timer(logger, "s10_vcp"):
            stage2_by = {
                s: bool(features.loc[s, "stage2"]) if s in features.index else False
                for s in watchlist_symbols
            }
            vcp = detect_all(settings, watchlist_symbols, symbol_frames.frames, stage2_by)

        # --- Stage 11-13 ---
        with stage_timer(logger, "s11_13_decide") as m:
            entry = evaluate_entries(settings, details, sector_agg, industry_agg, vcp, features, regime.regime)
            risk = compute_risk(settings, entry.candidates)
            rated = rate_confidence(risk.candidates, vcp, momentum)
            m["candidates"] = len(rated)
        summary["candidate_count"] = len(rated)

        # --- persist analysis snapshots ---
        candidates_out = _candidates_frame(rated)
        persist_analysis_snapshots(store, target, vcp, candidates_out, momentum.to_frame())

        # --- Stage 14: delivery ---
        with stage_timer(logger, "s14_delivery"):
            _deliver(settings, target, regime, wl, sector_agg, industry_agg,
                     details, rated, momentum, risk.portfolio_exposure, master,
                     entry.failures, vcp)

        summary["status"] = "success"
        logger.info("pipeline success: %s", summary)

    except Exception as exc:  # noqa: BLE001
        summary["status"] = "failed"
        summary["error"] = str(exc)
        logger.exception("pipeline failed: %s", exc)
        _notify_failure(settings, target, exc)
    finally:
        _write_run_log(store, run_id, target, started, summary)

    return summary


def _candidates_frame(rated: pd.DataFrame) -> pd.DataFrame:
    if rated.empty:
        return pd.DataFrame(columns=_TRADE_CANDIDATE_COLS)
    out = rated.copy()
    for col in _TRADE_CANDIDATE_COLS:
        if col not in out.columns:
            out[col] = None
    return out[_TRADE_CANDIDATE_COLS]


def _deliver(settings, target, regime, wl, sector_agg, industry_agg,
             details, rated, momentum, exposure, master, entry_failures=None,
             vcp_results=None) -> None:

    # TradingView list: ALWAYS the full 100 watchlist — never just candidates
    ex_map = master.set_index("symbol")["exchange"].to_dict() if not master.empty else {}
    from .delivery.tradingview import build_symbol_list
    tv_list = build_symbol_list(settings, list(wl.watchlist.index), ex_map)

    export_watchlist_file(
        settings,
        list(wl.watchlist.index),
        f"data_cache/tradingview_{target.isoformat()}.txt",
        ex_map,
    )

    # Compute Tier 1: Candidates in Making
    # Stocks that failed ONLY at VCP gate — passed everything else
    vcp_only_fail = {
        sym: reason for sym, reason in (entry_failures or {}).items()
        if "VCP pattern not complete" in reason
    }
    candidates_in_making = _build_tier(details, vcp_only_fail)

    # Compute Tier 2: VCP Watch
    # Stocks that passed VCP but failed some other gate
    vcp_passed_syms = set()
    if vcp_results is not None and not vcp_results.empty:
        vcp_passed_syms = set(
            vcp_results[vcp_results["vcp_pass"] == True]["symbol"].tolist()
        )
    vcp_watch_fails = {
        sym: reason for sym, reason in (entry_failures or {}).items()
        if sym in vcp_passed_syms and "VCP pattern not complete" not in reason
    }
    vcp_watch = _build_tier(details, vcp_watch_fails)

    ctx = ReportContext(
        scan_date=target,
        regime=regime.regime,
        universe_size=wl.universe_size,
        watchlist_size=wl.watchlist_size,
        sector_agg=sector_agg,
        industry_agg=industry_agg,
        stock_details=details,
        candidates=rated,
        momentum=momentum,
        tradingview_list=tv_list,
        portfolio_exposure=exposure,
        disclaimer=settings.get("delivery", "disclaimer", default=""),
        entry_failures=entry_failures or {},
        candidates_in_making=candidates_in_making,
        vcp_watch=vcp_watch,
    )
    subject = _subject(target, regime.regime, rated)
    gmail_delivery.send_gmail(settings, subject, render_gmail_html(ctx))
    discord_delivery.send_discord(settings, render_discord(ctx))


def _build_tier(details: pd.DataFrame, fail_map: dict) -> pd.DataFrame:
    """Build a tier frame from stock_details filtered to symbols in fail_map."""
    if not fail_map or details.empty:
        return pd.DataFrame()
    syms = list(fail_map.keys())
    rows = details[details["symbol"].isin(syms)].copy()
    rows["gate_failed"] = rows["symbol"].map(fail_map)
    return rows.sort_values("score", ascending=False).reset_index(drop=True)


def _subject(target: dt.date, regime: str, rated: pd.DataFrame) -> str:
    names = ", ".join(rated["symbol"].head(3)) if not rated.empty else "no candidates"
    return (
        f"[{SOURCE_TAG}] ONKAR VCP \u2022 {target:%d-%b-%Y} \u2022 {regime} "
        f"\u2022 {len(rated)} candidates ({names})"
    )


def _notify_failure(settings: Settings, target, exc: Exception) -> None:
    msg = f"\u26a0\ufe0f ONKAR VCP run FAILED for {target}: {exc}"
    try:
        discord_delivery.send_discord(settings, msg)
    except Exception:  # noqa: BLE001
        logger.error("failure notification also failed")


def _write_run_log(store, run_id, target, started, summary) -> None:
    try:
        store.append_run_log(
            {
                "run_date": target.isoformat() if target else dt.date.today().isoformat(),
                "run_id": run_id,
                "start_ts": started.isoformat(),
                "end_ts": dt.datetime.now(dt.timezone.utc).isoformat(),
                "status": summary.get("status"),
                "qualified_count": summary.get("qualified_count", 0),
                "watchlist_count": summary.get("watchlist_count", 0),
                "candidate_count": summary.get("candidate_count", 0),
                "error": summary.get("error"),
            }
        )
    except Exception:  # noqa: BLE001
        logger.error("failed to write run_log")
