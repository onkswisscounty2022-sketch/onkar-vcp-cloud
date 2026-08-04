# Implementation Plan

## Overview

This plan builds the ONKAR VCP Momentum System bottom-up: foundation (config, storage, ingestion, indicators) first, then Stages 1–14 in pipeline order, then orchestration, VM deployment, and first-run validation on GCP. Each task is incremental, produces testable code, and cites the requirements it fulfills. We execute one task at a time and review before moving on.

## Task Dependency Graph

```
1 (skeleton/config)
├─► 2 (BigQuery storage)
│     └─► 10, 11, 17 (persist, momentum intel, orchestration)
├─► 3 (ingestion/universe) ──► 4 (indicators)
│                                 └─► 5 ─► 6 ─► 7 ─► 8 ─► 9
│                                              (filter→score→watchlist→intel→regime)
4 ─► 12 (VCP)
8,9,12 ─► 13 (entry) ─► 14 (risk) ─► 15 (confidence) ─► 16 (delivery)
10,11,16 ─► 17 (orchestration) ─► 18 (VM deploy) ─► 19 (first-run validation)
```

Foundation order: **1 → 2 → 3 → 4**. Stages then flow **5 → 6 → 7 → 8 → 9**, with **12 (VCP)** depending only on **4**. Entry/risk/confidence/delivery (**13–16**) depend on the intel + VCP outputs. Orchestration (**17**) wires everything; **18** deploys; **19** validates live.

```json
{
  "waves": [
    { "wave": 1, "tasks": ["1"], "dependsOn": [] },
    { "wave": 2, "tasks": ["2", "3"], "dependsOn": ["1"] },
    { "wave": 3, "tasks": ["4"], "dependsOn": ["3"] },
    { "wave": 4, "tasks": ["5"], "dependsOn": ["4"] },
    { "wave": 5, "tasks": ["6"], "dependsOn": ["5"] },
    { "wave": 6, "tasks": ["7"], "dependsOn": ["6"] },
    { "wave": 7, "tasks": ["8", "12"], "dependsOn": ["7", "4"] },
    { "wave": 8, "tasks": ["9"], "dependsOn": ["8", "2"] },
    { "wave": 9, "tasks": ["10", "11"], "dependsOn": ["8", "2"] },
    { "wave": 10, "tasks": ["13"], "dependsOn": ["8", "9", "12"] },
    { "wave": 11, "tasks": ["14"], "dependsOn": ["13"] },
    { "wave": 12, "tasks": ["15"], "dependsOn": ["14"] },
    { "wave": 13, "tasks": ["16"], "dependsOn": ["15"] },
    { "wave": 14, "tasks": ["17"], "dependsOn": ["10", "11", "16"] },
    { "wave": 15, "tasks": ["18"], "dependsOn": ["17"] },
    { "wave": 16, "tasks": ["19"], "dependsOn": ["18"] }
  ]
}
```

## Tasks

- [x] 1. Project skeleton and configuration
  - Create the `onkar_vcp/` package structure, `requirements.txt`, and `README.md`
  - Implement `config.py` to load and validate `config/settings.yaml` (weights, thresholds, capital, risk %, VCP bands, lookback windows) and `config/holidays.yaml`
  - Implement `logging_setup.py` for structured per-stage logging
  - _Requirements: 17.1, 17.3_

- [x] 2. BigQuery storage layer
- [x] 2.1 Implement `storage/schema.py` defining all tables (prices, watchlist, stock_details, sector_history, industry_history, market_history, vcp_results, trade_candidates, momentum_intel, run_log) partitioned by date
  - _Requirements: 10.1, 10.2, 10.4_
- [x] 2.2 Implement `storage/bq.py` with dataset/table creation, idempotent per-date writes (delete-partition-then-insert), and date-range read helpers
  - Write unit tests for idempotent write behavior against a mocked/stubbed BQ client
  - _Requirements: 10.3, 17.4_

- [x] 3. Data ingestion and universe
- [x] 3.1 Implement `data/ingest.py` to download official NSE/BSE daily bhavcopy with retry/backoff and normalize to the canonical `prices` schema
  - Validate bhavcopy fetch works from the target environment; wire official archive URLs as a fallback path
  - _Requirements: 2.1, 2.2, 2.3, 2.5_
- [x] 3.2 Implement `data/validate.py` (missing OHLC, non-negative volume, sane ranges) with quarantine + logging
  - Write unit tests over good/bad fixture rows
  - _Requirements: 2.7_
- [x] 3.3 Implement `data/universe.py`: symbol master build, ETF/index exclusion, NSE/BSE dedup, sector/industry mapping with Unknown handling
  - _Requirements: 2.6, 3.4, 6.2_
- [x] 3.4 Implement `scripts/init_backfill.py` to replay ~6 months of official bhavcopy into `prices`, guarded to run only when history is empty
  - _Requirements: 2.4_

- [x] 4. Indicators library
  - Implement `indicators.py`: EMA(10/20/50/200), ROC(30/60), ATR, 52-week high, and RS vs NIFTY 500
  - Write unit tests against known numeric fixtures
  - _Requirements: 4.2, 4.3, 4.4, 4.5_

- [x] 5. Stage 1 — universe filter
  - Implement `stages/s01_filter.py`: tradable check, >=200 days, min liquidity, min traded value, exclusions, with per-symbol exclusion reasons
  - Unit test the subset invariant and exclusion recording
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

- [x] 6. Stage 2 — scoring and ranking
  - Implement `stages/s02_score.py`: six weighted factors (30/25/15/15/10/5) normalized to 0–100, deterministic ranking with tie-break
  - Unit test determinism and weight application
  - _Requirements: 4.1, 4.6, 4.7_

- [x] 7. Stage 3 — Top-100 watchlist
  - Implement `stages/s03_watchlist.py`: top 100 by rank, distinct universe/watchlist sizes
  - Unit test the fewer-than-100 case and distinct-size invariant
  - _Requirements: 5.1, 5.2, 5.3_

- [x] 8. Stages 4–6 — stock, sector, industry intelligence
- [x] 8.1 Implement `stages/s04_stock_intel.py` (per-stock detail rows)
  - _Requirements: 6.1, 6.2_
- [x] 8.2 Implement `stages/s05_sector_intel.py` (avg score, count, power, rank)
  - _Requirements: 7.1, 7.2_
- [x] 8.3 Implement `stages/s06_industry_intel.py` (avg score, count, power, rank)
  - _Requirements: 8.1, 8.2_

- [x] 9. Stage 7 — market regime
  - Implement `stages/s07_market_regime.py`: Bull/Recovery/Correction/Bear from NIFTY 50 trend + breadth
  - Unit test each regime branch with synthetic index data
  - _Requirements: 9.1, 9.2, 9.3_

- [x] 10. Stage 8 — persist snapshots
  - Implement `stages/s08_persist.py`: idempotent writes of all snapshot tables, invoked only after Stages 1–7 succeed
  - Unit test fail-safe (no partial snapshot) and idempotency
  - _Requirements: 10.1, 10.2, 10.3, 1.6_

- [x] 11. Stage 9 — momentum intelligence engine
  - Implement `stages/s09_momentum_intel.py`: Emerging Leaders, Persistent Leaders, Sector/Industry Rotation, Weakening Leaders, entry-timing sequence via BigQuery SQL over history
  - Handle partial windows when history is short
  - Unit test streak and rank-improvement logic on synthetic snapshots
  - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7_

- [x] 12. Stage 10 — VCP detection
  - Implement `stages/s10_vcp.py`: Stage-2 gate, contraction detection (decreasing depths), volume dryness, 10–20 EMA proximity, tight-close pivot, pivot price, breakout flag
  - Unit test valid VCP, downtrend reject, non-contracting reject, volume-not-drying reject, pivot/breakout computation
  - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8_

- [x] 13. Stage 11 — entry engine
  - Implement `stages/s11_entry.py`: require all critical conditions; record first failing condition otherwise
  - Unit test gating and failure recording
  - _Requirements: 13.1, 13.2, 13.3_

- [x] 14. Stage 12 — risk engine
  - Implement `stages/s12_risk.py`: entry/stop/risk-per-share, position size from capital and risk %, portfolio exposure; reject non-positive risk
  - Unit test position-sizing and zero/negative-risk rejection
  - _Requirements: 14.1, 14.2, 14.3, 14.4_

- [x] 15. Stage 13 — confidence rating
  - Implement `stages/s13_confidence.py`: confidence % from aligned factors, reasons list, sort candidates descending
  - Unit test ordering and reason assembly
  - _Requirements: 15.1, 15.2, 15.3_

- [x] 16. Stage 14 — delivery
- [x] 16.1 Implement `delivery/tradingview.py` (NSE:/BSE: symbol-list export)
  - _Requirements: 16.1_
- [x] 16.2 Implement `delivery/report_html.py` and `report_text.py` matching the existing dashboard layout plus new sections and disclaimer; distinct universe/watchlist sizes
  - Golden-file tests for both renderers
  - _Requirements: 16.2, 16.3, 16.6, 16.7_
- [x] 16.3 Implement `delivery/gmail.py` and `delivery/discord.py` reading secrets from Secret Manager, with retry and non-aborting failure handling
  - _Requirements: 16.4, 16.5, 17.2_

- [x] 17. Pipeline orchestration
  - Implement `pipeline.py` and `scripts/run_daily.py`: run Stages 1–14 in order, holiday/weekend skip, run_log tracking, fail-safe on stage errors, failure notification
  - Integration test end-to-end over a small fixture dataset (stubbed BQ + mocked ingest)
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6_

- [x] 18. GCP VM deployment
  - Write `deploy/vm_setup.sh`, `deploy/onkar-vcp.service`, `deploy/onkar-vcp.timer` (20:00 IST), and README deploy steps
  - Configure least-privilege service account (BigQuery, Secret Manager, logging) and no inbound ports
  - Document Secret Manager setup for Gmail app password and Discord webhook
  - _Requirements: 1.1, 17.2, 17.4, 17.5_

- [ ] 19. First-run validation on GCP
  - Run `init_backfill.py` to seed 6 months, then a manual pipeline run; verify snapshots, reports, and TradingView export
  - Tune `settings.yaml` (power formula, VCP bands) so the dashboard matches expected output
  - _Requirements: 2.4, 10.1, 16.2_

## Notes

- **Testing**: unit tests accompany each stage; integration tests use a stubbed BigQuery layer and mocked ingestion so no live-market calls occur in CI.
- **Highest-risk item**: bhavcopy fetching from a GCP VM (Task 3.1). We validate this early; if NSE blocks the VM IP, the official archive URLs are the fallback.
- **Tuning deferred to Task 19**: the exact "power" formula and VCP depth bands are placed in `settings.yaml` and calibrated against real output during first-run validation.
- **Secrets**: Gmail app password and Discord webhook are created in Secret Manager during Task 18; never committed to the repo.
- We execute tasks one at a time; after each, you review and we proceed.
