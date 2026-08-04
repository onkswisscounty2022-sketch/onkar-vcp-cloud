# Design Document

## Overview

The ONKAR VCP Momentum System is a Python batch application that runs once per trading day at 20:00 IST on a Google Cloud Compute Engine VM. A single orchestrated pipeline executes Stages 1–14: ingest EOD data, filter the universe, score and rank stocks, build the Top-100 watchlist, collect stock/sector/industry/market intelligence, persist daily snapshots to BigQuery, compute historical momentum intelligence, detect VCP patterns, run the entry and risk engines, rate confidence, and deliver a TradingView watchlist plus Gmail and Discord reports.

The system is intentionally a **batch job, not a service**: no inbound ports, no web server. It wakes on a timer, runs to completion, writes results, sends reports, and exits.

### Design goals
- **Correctness of history**: snapshots are idempotent and only written on a fully successful run, so historical analysis is never corrupted.
- **Cost efficiency**: BigQuery for storage/analytics (free-tier friendly), a small VM, free EOD data. Target near-zero monthly cost against the available GCP credit.
- **Configurability**: all thresholds (liquidity, capital, risk %, VCP bands, lookback windows) live in a config file.
- **Determinism**: identical input data yields identical scores, ranks, and candidates.
- **Modularity**: each stage is an independent, testable module with typed inputs/outputs.

## Architecture

### High-level flow

```
Cloud Scheduler (or systemd timer)  ──20:00 IST──►  Compute Engine VM
                                                          │
                                                          ▼
                                              ┌───────────────────────┐
                                              │   pipeline.run(date)   │
                                              └───────────┬───────────┘
                                                          ▼
   ingest ─► filter ─► score ─► watchlist ─► stock/sector/industry/market intel
      │                                                   │
      ▼                                                   ▼
  BigQuery (raw prices, snapshots)  ◄────────  persist snapshots (idempotent)
                                                          │
                                                          ▼
                    momentum intel ─► VCP detect ─► entry engine ─► risk engine
                                                          │
                                                          ▼
                              confidence rating ─► delivery (TradingView + Gmail + Discord)
```

### Deployment topology (GCP)

- **Compute Engine VM**: `e2-small` (2 vCPU burst, 2 GB RAM) running Debian, Python 3.11. Sufficient for a daily batch over ~2000 symbols. Can scale to `e2-medium` if VCP/backfill needs more memory.
- **Scheduling**: a **systemd timer** on the VM firing at 20:00 IST (`Asia/Kolkata`). This keeps everything self-contained on the VM as the stakeholder requested (no external trigger needed). Alternative documented: Cloud Scheduler + startup — but systemd timer is simpler for a single always-on small VM.
- **BigQuery**: dataset `onkar_vcp` holding raw prices and all snapshot tables.
- **Secret Manager**: stores Gmail app password and Discord webhook URL.
- **Cloud Logging**: structured logs from the VM via the logging agent.
- **IAM**: VM service account with only `roles/bigquery.dataEditor`, `roles/bigquery.jobUser`, `roles/secretmanager.secretAccessor`, `roles/logging.logWriter`.

Note on the VM being always-on: a small VM left running costs roughly a few hundred rupees/month against the ₹26k credit — comfortably affordable. If cost needs trimming later, the VM can auto-stop after the run and be started by a Cloud Scheduler + start API call, but that is an optional optimization, not part of v1.

### Project structure

```
onkar_vcp/
├── config/
│   ├── settings.yaml          # thresholds, weights, lookbacks, capital, risk%
│   └── holidays.yaml          # NSE trading holidays
├── onkar_vcp/
│   ├── __init__.py
│   ├── pipeline.py            # orchestrator (Stages 1–14)
│   ├── config.py              # loads + validates settings
│   ├── logging_setup.py
│   ├── data/
│   │   ├── ingest.py          # bhavcopy download, daily + 6-month backfill
│   │   ├── universe.py        # symbol master, NSE/BSE dedup, sector/industry map
│   │   └── validate.py        # data validation + quarantine
│   ├── indicators.py          # EMA, ROC, ATR, 52w high, RS
│   ├── stages/
│   │   ├── s01_filter.py
│   │   ├── s02_score.py
│   │   ├── s03_watchlist.py
│   │   ├── s04_stock_intel.py
│   │   ├── s05_sector_intel.py
│   │   ├── s06_industry_intel.py
│   │   ├── s07_market_regime.py
│   │   ├── s08_persist.py
│   │   ├── s09_momentum_intel.py
│   │   ├── s10_vcp.py
│   │   ├── s11_entry.py
│   │   ├── s12_risk.py
│   │   └── s13_confidence.py
│   ├── delivery/
│   │   ├── tradingview.py      # symbol-list export
│   │   ├── report_html.py      # Gmail HTML dashboard
│   │   ├── report_text.py      # Discord compact text
│   │   ├── gmail.py
│   │   └── discord.py
│   └── storage/
│       ├── bq.py               # BigQuery client + schema + idempotent writes
│       └── schema.py
├── scripts/
│   ├── run_daily.py            # entrypoint invoked by systemd timer
│   └── init_backfill.py        # one-time 6-month history seeding
├── deploy/
│   ├── vm_setup.sh             # provision Python, deps, service account
│   ├── onkar-vcp.service
│   └── onkar-vcp.timer         # 20:00 IST daily
├── tests/
├── requirements.txt
└── README.md
```

## Data sources and ingestion

This is the highest-risk area, so it is designed with a primary source and a fallback.

### Daily EOD data
- **Primary**: official NSE bhavcopy (the daily EOD CSV/zip published after market close) and BSE bhavcopy. These are free and authoritative.
- **Library approach**: use a maintained Python library for NSE/BSE data (e.g., `jugaad-data` / bhavcopy utilities) to avoid brittle hand-rolled scraping, wrapped behind our own `ingest.py` interface so the source can be swapped.

### 6-month auto-backfill (first run)
The backfill uses the **same official bhavcopy source** as the daily incremental, for full consistency between historical and live data (stakeholder requirement):
- **Bhavcopy replay**: download the ~125 daily NSE/BSE bhavcopies covering the last 6 months and assemble per-symbol OHLCV series. Fully official and identical in format to the daily feed, so indicators computed on backfilled history match those computed on live data exactly.
- The backfill is a one-time `scripts/init_backfill.py` run guarded so it only executes when the historical database is empty. Downloads are cached, retried with backoff, and skipped for holidays/weekends.

The ingest layer normalizes bhavcopy into the canonical `prices` schema so downstream stages never care about the date range.

### Symbol universe and sector/industry mapping
- A **symbol master** is built from the NSE/BSE equity lists (series EQ etc.), excluding ETFs/indices.
- Sector/industry mapping: sourced from a maintained mapping file (seeded from the NSE industry classification / a free provider) stored in BigQuery and refreshed periodically. Unknowns are labeled and logged.

### Deduplication
When a symbol exists on both exchanges, NSE is authoritative; BSE-only symbols passing liquidity are retained with a `BSE:` prefix for TradingView.

## Storage design (BigQuery)

Dataset: `onkar_vcp`. All snapshot tables are **partitioned by `scan_date`** for cheap date-range queries and idempotent per-day replacement (delete-partition-then-insert, or `MERGE`).

### Tables

**`prices`** (raw daily OHLCV, the backbone for indicators)
| column | type | notes |
|---|---|---|
| symbol | STRING | canonical NSE symbol |
| exchange | STRING | NSE / BSE |
| date | DATE | partition key |
| open, high, low, close | FLOAT64 | |
| volume | INT64 | |
| adj_close | FLOAT64 | |
Partitioned by `date`, clustered by `symbol`.

**`strategy1_watchlist`** — rank, score, symbol, scan_date
**`strategy1_stock_details`** — symbol, sector, industry, score, rank, ema10/20/50/200, roc30, roc60, stage2 (BOOL), high_52w, scan_date
**`sector_history`** — sector, avg_score, stock_count, power, rank, scan_date
**`industry_history`** — industry, sector, avg_score, stock_count, power, rank, scan_date
**`market_history`** — regime (STRING), benchmark metrics, scan_date
**`vcp_results`** — symbol, vcp_pass (BOOL), num_contractions, depths (ARRAY<FLOAT64>), volume_dry (BOOL), pivot_price, base_depth, breakout (BOOL), scan_date
**`trade_candidates`** — symbol, confidence, entry, stop, risk_per_share, position_size, capital_alloc, reasons (ARRAY<STRING>), scan_date
**`momentum_intel`** — insight_type (STRING), symbol/sector/industry, detail (STRING), value, scan_date
**`run_log`** — run_id, start_ts, end_ts, status, qualified_count, watchlist_count, candidate_count, error

Idempotency: before writing a snapshot for `scan_date`, the writer deletes any existing rows for that date in that table within the same job, then inserts — guaranteeing R10.3.

## Data Models

The canonical Python data models (dataclasses) that flow between stages, mirrored by the BigQuery tables above:

```python
@dataclass
class PriceBar:
    symbol: str; exchange: str; date: date
    open: float; high: float; low: float; close: float
    volume: int; adj_close: float

@dataclass
class ScoredStock:
    symbol: str; sector: str; industry: str
    score: float; rank: int
    ema10: float; ema20: float; ema50: float; ema200: float
    roc30: float; roc60: float
    stage2: bool; high_52w: float; rs: float

@dataclass
class SectorAgg:
    sector: str; avg_score: float; stock_count: int; power: float; rank: int

@dataclass
class IndustryAgg:
    industry: str; sector: str; avg_score: float; stock_count: int; power: float; rank: int

@dataclass
class MarketRegime:
    regime: str            # Bull | Recovery | Correction | Bear
    breadth_pct: float; index_trend: str

@dataclass
class VcpResult:
    symbol: str; vcp_pass: bool; num_contractions: int
    depths: list[float]; volume_dry: bool
    pivot_price: float; base_depth: float; breakout: bool

@dataclass
class TradeCandidate:
    symbol: str; confidence: float
    entry: float; stop: float; risk_per_share: float
    position_size: int; capital_alloc: float
    reasons: list[str]

@dataclass
class MomentumInsight:
    insight_type: str      # emerging | persistent | sector_rotation | industry_rotation | weakening
    key: str               # symbol / sector / industry
    detail: str; value: float; partial: bool
```

The BigQuery table definitions in the **Storage design** section above are the persisted representation of these models, all partitioned by `scan_date`.

## Components and Interfaces

### indicators.py
Pure functions over a per-symbol price DataFrame:
- `ema(series, span)` for 10/20/50/200
- `roc(series, window)` for 30/60
- `atr(df, window)` (Wilder)
- `high_52w(series)`
- `relative_strength(stock_close, benchmark_close, window)` — ratio-based RS vs the NIFTY 500 benchmark
All return numeric series/values; no I/O. This is where most unit tests live.

### Stage 1 — s01_filter.py
Input: symbol master + `prices`. Applies: tradable/not-suspended, >=200 rows, min liquidity (avg volume), min avg daily traded value (avg close×volume), exclude ETF/index. Output: `QualifiedUniverse` (list of symbols) + per-symbol exclusion reasons.

### Stage 2 — s02_score.py
Computes the six factors, normalizes each to 0–1, applies weights (30/25/15/15/10/5), sums to 0–100.
- **Stage-2 Trend (30)**: rewards price>EMA200, EMA rising, EMA stack (10>20>50>200).
- **Relative Strength (25)**: percentile of RS vs the NIFTY 500 benchmark across the universe.
- **Momentum (15)**: blend of ROC30/ROC60 percentile.
- **Near 52W High (15)**: `close / high_52w`.
- **Liquidity (10)** and **Volume (5)**: percentiles of traded value / recent volume.
Ranks by score desc; ties broken by (RS, then symbol) for determinism. The exact sub-formulas are captured here so they are reproducible; they can be tuned in `settings.yaml`.

### Stage 3 — s03_watchlist.py
Top 100 by rank. Reports watchlist_size and universe_size separately.

### Stages 4–6 — stock/sector/industry intel
Stock detail rows; sector/industry aggregates. **Power** = a function of average score × participation (stock_count), matching the stakeholder's existing "power" concept (e.g., `avg_score × sqrt(stock_count)` scaled — exact formula in config so it reproduces the current dashboard's numbers as closely as possible). Ranks assigned deterministically.

### Stage 7 — s07_market_regime.py
Classifies Bull/Recovery/Correction/Bear from the NIFTY 50 benchmark index: trend of index vs its EMA50/200, slope, and breadth (% of universe above EMA200).
- Bull: index above rising EMA200, strong breadth.
- Recovery: index reclaiming EMA200 / improving breadth after weakness.
- Correction: index below EMA50 but above EMA200 / falling breadth.
- Bear: index below falling EMA200, weak breadth.
Thresholds in config.

### Stage 8 — s08_persist.py
Writes all snapshot tables idempotently. Only invoked after Stages 1–7 succeed. Guards R1.6 (no partial snapshot).

### Stage 9 — s09_momentum_intel.py
BigQuery SQL over historical snapshots:
- **Emerging Leaders**: `rank[t-10] - rank[t]` desc.
- **Persistent Leaders**: consecutive-day streak in Top 10 >= 15 (gaps-and-islands SQL).
- **Sector/Industry Rotation**: linear trend of rank over 30 days (slope), most improving first.
- **Weakening Leaders**: former Top-10 with consistent rank+score decline over 10 days.
- **Entry-timing sequence**: first date each of {industry Top10, sector Top5, stock Top10, VCP breakout} occurred, per candidate.
If history < required window, computes partial and marks `partial=true`.

### Stage 10 — s10_vcp.py (VCP detection algorithm)
Per watchlist symbol, over the trailing base window (config, e.g., last 60–130 trading days):

1. **Phase 1 gate (mandatory)**: `stage2 == True` (EMA200 rising over N days AND close > EMA200). If false → return `vcp_pass=False` immediately.
2. **Detect contractions**: find swing highs/lows (local extrema with a configurable prominence). Each contraction = drop from a swing high to the subsequent swing low; depth = `(high - low)/high`. Collect contractions in time order.
3. **Contracting check**: require >=2 (config: 2–3) contractions where each depth is smaller than the previous, and depths fall within configurable bands (roughly 15% → 8–10% → 3–5%, with tolerance).
4. **Volume dryness**: average volume within each contraction must be lower than the previous contraction; final contraction avg volume must be below a "dry" threshold (e.g., < 60% of the base-period average). 
5. **Pivot proximity**: during the final contraction, price is near the 10–20 EMA (within a config band).
6. **Tight close**: last 3 daily closes within a tight range (config %), or an inside bar at the pivot.
7. **Pivot price**: high of the pivot day / mother candle (the last consolidation candle). Entry trigger = a buy above this high.
8. **Breakout flag**: today's close > pivot AND today's volume >= 1.5× average.

Output: `VcpResult(symbol, vcp_pass, num_contractions, depths[], volume_dry, pivot_price, base_depth, breakout)`.

### Stage 11 — s11_entry.py
Candidate only if ALL: stage2, top-score (config threshold or top-N), top-sector (sector rank within top-K), top-industry, RS rising (RS slope > 0 over lookback), vcp_pass, price within config band of pivot (or breakout), regime in {Bull, Recovery}. Records the first failing condition otherwise.

### Stage 12 — s12_risk.py
`entry = pivot`; `stop = min(last_contraction_low, entry - atr_mult*ATR)`; `risk_per_share = entry - stop`. If `risk_per_share <= 0` → reject. `position_size = floor((capital * risk_pct) / risk_per_share)`; `capital_alloc = position_size * entry`. Aggregate `portfolio_exposure = sum(capital_alloc)`.

### Stage 13 — s13_confidence.py
Confidence = weighted sum of satisfied factors (stage2, sector rank, industry rank, score-rising, vcp tightness, near-pivot, volume-dry, accumulation-likely from momentum intel) mapped to 0–100%. Reasons list = the satisfied factors. Candidates sorted by confidence desc.

### Stage 14 — delivery/
- **tradingview.py**: emits `NSE:SYM,NSE:SYM,...` (BSE where needed) file + inline string.
- **report_html.py**: rebuilds the stakeholder's existing Gmail dashboard layout (market status, watchlist/universe sizes as distinct values, top sectors, top industries, industry of the day, industry leaders, top focus stocks, footer) and appends the new blocks (trade candidates, emerging/persistent leaders, sector/industry rotation, weakening leaders, TradingView line, disclaimer).
- **report_text.py**: same content in the compact Discord style already in use.
- **gmail.py**: sends via SMTP using a Gmail app password from Secret Manager.
- **discord.py**: posts via webhook URL from Secret Manager.
Failures retry; final failure is logged without aborting the whole run (R16.5).

## Error handling

- **Stage isolation**: each stage raises typed exceptions; the orchestrator wraps stages, logs stage context, and marks the run failed.
- **Fail-safe snapshots**: persistence (Stage 8) runs only after 1–7 succeed; delivery/VCP/entry failures do not corrupt the historical snapshot already committed (but momentum/VCP/candidate outputs for the day are best-effort and clearly marked if missing).
- **Data outages**: bhavcopy download retries with exponential backoff; on final failure the run aborts and a failure alert is sent.
- **Idempotent reruns**: re-running for the same date replaces that date's rows, so a failed run can be safely retried.

## Testing strategy

- **Unit tests**: `indicators.py` (EMA/ROC/ATR/RS against known fixtures), scoring normalization/weights, VCP detection on synthetic price series (valid VCP, downtrend reject, non-contracting reject, volume-not-drying reject), risk math edge cases (zero/negative risk).
- **Integration tests**: run the pipeline against a small fixture dataset in a BigQuery sandbox (or an in-memory/`pandas` stub of the BQ layer) verifying snapshot idempotency and end-to-end candidate output.
- **Golden-file tests**: report generators produce expected HTML/text for a fixed input.
- **Backfill test**: seed a short synthetic history and verify momentum-intel windows compute correctly and mark partial when history is short.
- No live-market calls in tests; the ingest layer is mocked.

## Correctness Properties

These are invariants the implementation and tests must uphold:

### Property 1: Deterministic scoring
Given identical `prices` input, Stage 2 produces identical scores and ranks across runs. Ties break by (RS desc, symbol asc).
**Validates: Requirements 4.7**

### Property 2: Subset invariant
`qualified_universe ⊆ raw_universe` and `watchlist ⊆ qualified_universe`; `|watchlist| ≤ 100`.
**Validates: Requirements 3.5, 5.1**

### Property 3: Distinct sizes
Reported `universe_size` and `watchlist_size` are computed independently and never coerced to be equal.
**Validates: Requirements 5.3, 16.6**

### Property 4: VCP monotonic contraction
If `vcp_pass` is true then `depths` is strictly decreasing and volume per contraction is non-increasing with the final contraction below the dryness threshold.
**Validates: Requirements 12.2, 12.3**

### Property 5: VCP uptrend gate
`vcp_pass` implies `stage2 == True`.
**Validates: Requirements 12.1**

### Property 6: Risk positivity
Every emitted `TradeCandidate` has `risk_per_share > 0` and `position_size ≥ 0`.
**Validates: Requirements 14.4**

### Property 7: Candidate gating
A `TradeCandidate` exists only if all entry conditions hold; otherwise the failing condition is recorded.
**Validates: Requirements 13.1, 13.2**

### Property 8: Snapshot idempotency
Writing snapshots for a given `scan_date` twice yields the same table state as writing once.
**Validates: Requirements 10.3**

### Property 9: Fail-safe history
No snapshot rows are persisted for a `scan_date` unless Stages 1–7 all succeeded for that date.
**Validates: Requirements 1.6**

### Property 10: Confidence ordering
Emitted candidates are sorted by `confidence` descending.
**Validates: Requirements 15.3**

## Resolved and open design decisions

**Resolved:**
- **Backfill source**: pure official NSE/BSE bhavcopy replay for the 6-month seed (same source as the daily feed) — ensures historical and live indicators are identical.
- **Benchmark index**: NIFTY 500 for Relative Strength, NIFTY 50 for market-regime classification. (S&P 500 was considered but rejected: it is a US index and would misrepresent Indian stock RS and market regime.)

**Still open (defaults proposed; can tune in `settings.yaml` after first live output):**
1. **VCP base window** length and exact depth-band tolerances — proposed defaults in the Stage 10 section.
2. **VM always-on vs auto-stop** — v1 keeps it always-on for simplicity; auto-stop optimization deferred.
3. **Sector/industry mapping source** — proposed to seed from NSE industry classification; confirm if you have a preferred mapping so the dashboard sectors match your current one.
