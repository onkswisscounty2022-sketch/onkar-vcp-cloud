# Requirements Document

## Introduction

The ONKAR VCP Momentum System is an automated, end-to-end swing-trading decision engine for the Indian equity market (NSE primary, BSE secondary). It runs as a single daily batch job on a Google Cloud Compute Engine VM, triggered automatically at 20:00 IST every trading day.

The system is a multi-layer funnel. It ingests end-of-day (EOD) data for the full NSE/BSE universe, filters it to a qualified universe, scores and ranks stocks, builds a Top-100 watchlist, collects stock/sector/industry/market intelligence, persists daily snapshots to a historical database (BigQuery), computes historical momentum intelligence over that history, detects VCP chart patterns, runs an entry and risk engine, produces confidence-rated trade candidates, and finally delivers the output as a TradingView-importable watchlist plus a Gmail and Discord dashboard report.

The core philosophy: the scanner does not buy stocks. It progressively answers more important questions — what is strong today, which sectors/industries attract institutional money, what is strengthening over weeks, which charts show high-probability VCP entries, which fit the current market regime, and how much to risk — and only when all layers align does it produce a trading candidate. This build is a complete, fresh implementation of Stages 1–14.

### Key non-negotiables (from stakeholder)
- Data source is free official NSE/BSE EOD bhavcopy; no paid data feed.
- No historical data is supplied by the stakeholder; the system itself must auto-fetch approximately 6 months of historical EOD data on first run to seed the database so the intelligence layer works from day one.
- Implemented in Python and run automatically on a Google Cloud Compute Engine VM instance (stakeholder has an active GCP account with credit available).
- Runs once per trading day at 20:00 IST on a VM instance.
- Execution is not automated via broker; delivery is a TradingView watchlist import plus Gmail/Discord reports; manual trade decision by the user.
- Gmail/Discord message layout must preserve the stakeholder's existing dashboard style and add new intelligence, VCP, and risk sections.

## Glossary

- **Bhavcopy**: Official end-of-day price file published by NSE/BSE containing OHLCV for all listed instruments.
- **Qualified Universe**: The subset of the raw universe passing Stage 1 filters (tradable, liquid, 200+ days of history).
- **Watchlist**: The Top-100 stocks by score from the qualified universe.
- **Stage 2**: A Weinstein-style uptrend state where the 200 EMA is rising and price trades above it.
- **VCP**: Volatility Contraction Pattern — a base of successively shallower pullbacks on drying volume before a breakout.
- **Pivot**: The high of the pivot day / mother candle; the breakout trigger level.
- **ROC**: Rate of Change over a lookback window (e.g., ROC30, ROC60).
- **ATR**: Average True Range, used for volatility-based stop placement.
- **Market Regime**: Daily classification of the market as Bull, Recovery, Correction, or Bear.
- **Snapshot**: The dated set of records (watchlist, stock details, sector/industry/market history) persisted each day.
- **Confidence**: A percentage rating summarizing how many alignment factors a candidate satisfies.

## Requirements

### Requirement 1: Scheduled daily execution on a VM

**User Story:** As a swing trader, I want the entire pipeline to run automatically at 8 PM IST every trading day on a cloud VM, so that a fresh report is waiting for me each evening without any manual action.

#### Acceptance Criteria
1. WHEN the system clock reaches 20:00 IST on a scheduled day THEN the VM SHALL trigger the full pipeline (Stages 1–14) without manual intervention.
2. WHEN the current day is a known NSE trading holiday or weekend THEN the system SHALL skip the run and log the reason.
3. WHEN a pipeline run starts THEN the system SHALL record a run identifier, start timestamp, and status of started.
4. WHEN a pipeline run completes THEN the system SHALL record end timestamp, status of success or failed, and a summary containing qualified count, watchlist count, and candidate count.
5. IF any stage fails THEN the system SHALL log the error with stage context AND SHALL send a failure notification to Gmail/Discord instead of a partial report.
6. WHEN a run fails partway THEN the system SHALL NOT persist an incomplete daily snapshot that could corrupt historical analysis.

### Requirement 2: Data ingestion (EOD bhavcopy and auto-backfill)

**User Story:** As a trader, I want the system to fetch official free EOD data daily and to auto-seed itself with roughly 6 months of history on first run, so that both today's scan and long-term intelligence are accurate from day one.

#### Acceptance Criteria
1. WHEN a run starts THEN the system SHALL download the official NSE EOD bhavcopy for the target date.
2. WHEN BSE data is required THEN the system SHALL download the official BSE EOD bhavcopy for the target date.
3. WHEN a bhavcopy download fails or is unavailable THEN the system SHALL retry with backoff a configurable number of times before failing the run.
4. WHEN the system runs for the first time and the historical database is empty THEN it SHALL automatically fetch approximately 6 months of historical daily EOD data for the universe and load it into the historical database before running the daily pipeline.
5. WHEN ingesting price data THEN the system SHALL store OHLCV plus adjusted values needed for EMA, ROC, and ATR calculations.
6. IF a symbol appears on both NSE and BSE THEN the system SHALL keep the NSE listing AND use BSE only for symbols not listed on NSE.
7. WHEN raw data is ingested THEN the system SHALL validate it for missing OHLC, non-negative volume, and sane price ranges AND quarantine bad rows with a log entry.

### Requirement 3: Stage 1 universe filter

**User Story:** As a trader, I want the raw universe reduced to only tradable, liquid stocks with enough history, so that analysis is not wasted on unsuitable instruments.

#### Acceptance Criteria
1. WHEN filtering the universe THEN the system SHALL include only instruments listed and tradable, not suspended, on the target date.
2. WHEN filtering THEN the system SHALL require at least 200 trading days of historical data per stock.
3. WHEN filtering THEN the system SHALL enforce a configurable minimum liquidity and minimum average daily traded value.
4. WHEN filtering THEN the system SHALL exclude ETFs, indices, and other non-equity or unsuitable instruments.
5. WHEN filtering completes THEN the qualified universe SHALL be a strict subset of the raw universe AND its count SHALL be logged.
6. WHEN a stock fails any mandatory condition THEN it SHALL be excluded AND the failing condition SHALL be recorded for auditability.

### Requirement 4: Stage 2 stock scoring

**User Story:** As a trader, I want each qualified stock scored 0–100 on a weighted model, so that I can rank strength objectively.

#### Acceptance Criteria
1. WHEN scoring a stock THEN the system SHALL compute a score out of 100 using weighted factors Stage-2 Trend 30, Relative Strength 25, Momentum 15, Near 52-Week High 15, Liquidity 10, and Volume 5.
2. WHEN computing the Stage-2 Trend factor THEN the system SHALL use trend structure based on EMA10, EMA20, EMA50, EMA200, and price position.
3. WHEN computing Relative Strength THEN the system SHALL measure the stock's performance relative to a market benchmark.
4. WHEN computing Momentum THEN the system SHALL use rate-of-change measures such as ROC30 and ROC60.
5. WHEN computing Near 52-Week High THEN the system SHALL measure proximity of current price to the 52-week high.
6. WHEN all stocks are scored THEN the system SHALL assign a rank where 1 is the highest score AND break ties deterministically.
7. WHEN scoring completes THEN each stock SHALL have a reproducible score given identical input data.

### Requirement 5: Stage 3 Top-100 watchlist

**User Story:** As a trader, I want only the strongest 100 stocks kept as the watchlist, so that downstream analysis focuses on quality.

#### Acceptance Criteria
1. WHEN the watchlist is built THEN the system SHALL keep the top 100 stocks by score and rank from the qualified universe.
2. IF the qualified universe has fewer than 100 stocks THEN the watchlist SHALL contain all qualified stocks AND the count SHALL be logged.
3. WHEN the watchlist is built THEN the watchlist size SHALL be reported separately from the qualified-universe size AND they SHALL NOT be forced equal.

### Requirement 6: Stage 4 stock intelligence

**User Story:** As a trader, I want detailed metrics stored per watchlist stock, so that I understand each name's technical state.

#### Acceptance Criteria
1. WHEN processing each watchlist stock THEN the system SHALL store sector, industry, score, rank, EMA10, EMA20, EMA50, EMA200, ROC30, ROC60, Stage-2 flag, and 52-week high.
2. WHEN a stock's sector or industry cannot be resolved THEN the system SHALL record it as Unknown AND log the gap.

### Requirement 7: Stage 5 sector intelligence

**User Story:** As a trader, I want watchlist stocks aggregated by sector, so that I can see which sectors are strongest.

#### Acceptance Criteria
1. WHEN aggregating by sector THEN the system SHALL compute average score, stock count, sector power, and sector rank.
2. WHEN sector aggregation completes THEN each sector SHALL have a deterministic rank.

### Requirement 8: Stage 6 industry intelligence

**User Story:** As a trader, I want watchlist stocks aggregated by industry, so that I can see which industries lead.

#### Acceptance Criteria
1. WHEN aggregating by industry THEN the system SHALL compute average score, stock count, industry power, and industry rank.
2. WHEN industry aggregation completes THEN each industry SHALL have a deterministic rank.

### Requirement 9: Stage 7 market intelligence

**User Story:** As a trader, I want the market regime classified daily, so that entries can be gated by market context.

#### Acceptance Criteria
1. WHEN determining the market regime THEN the system SHALL classify it as exactly one of Bull, Recovery, Correction, or Bear.
2. WHEN classifying THEN the system SHALL use benchmark index trend structure and breadth signals.
3. WHEN classification completes THEN the regime SHALL be stored with the day's snapshot.

### Requirement 10: Stage 8 historical database

**User Story:** As a trader, I want every day's stock, sector, industry, and market data persisted, so that long-term intelligence can be computed.

#### Acceptance Criteria
1. WHEN a run completes successfully THEN the system SHALL persist dated snapshots for watchlist, stock details, sector history, industry history, and market history to BigQuery.
2. WHEN persisting a snapshot THEN each row SHALL include the scan date.
3. IF a snapshot for the target date already exists THEN the system SHALL replace it idempotently rather than duplicate it.
4. WHEN snapshots are stored THEN they SHALL be queryable by date range for historical analysis.

### Requirement 11: Stage 9 momentum intelligence engine

**User Story:** As a trader, I want daily insights computed over historical snapshots, so that I can spot improving leadership before breakouts.

#### Acceptance Criteria
1. WHEN historical data is available THEN the system SHALL compute Emerging Leaders as the largest positive rank improvement over the last 10 trading days.
2. WHEN computing Persistent Leaders THEN the system SHALL identify stocks that stayed in the Top 10 for at least 15 consecutive trading days.
3. WHEN computing Sector Rotation THEN the system SHALL identify sectors with the strongest sustained rank improvement over the last 30 trading days.
4. WHEN computing Industry Rotation THEN the system SHALL identify industries entering leadership after sustained multi-week strength.
5. WHEN computing Weakening Leaders THEN the system SHALL identify former Top-10 stocks whose rank and score have consistently deteriorated.
6. WHEN computing entry-timing sequence THEN the system SHALL record per candidate the days on which its industry entered Top 10, sector entered Top 5, stock entered Top 10, and VCP breakout occurred.
7. IF fewer than the required days of history exist THEN the system SHALL compute what is possible AND clearly mark insights as partial.

### Requirement 12: Stage 10 VCP chart pattern detection

**User Story:** As a trader, I want the system to detect valid VCP setups using strict rules, so that only high-probability bases are flagged.

#### Acceptance Criteria
1. WHEN evaluating VCP Phase 1 prior uptrend THEN the system SHALL require the stock to be in Stage 2 with 200 EMA rising AND price above 200 EMA; IF not, the stock SHALL be rejected for VCP with no further VCP evaluation.
2. WHEN evaluating VCP Phase 2 contractions THEN the system SHALL detect at least 2 to 3 successive pullbacks where each contraction is shallower than the previous, for example approximately 15 percent then 8 to 10 percent then 3 to 5 percent.
3. WHEN evaluating VCP Phase 3 volume dryness THEN the system SHALL require volume in each contraction to be lower than the previous contraction with the final contraction volume near-dead and well below average.
4. WHEN evaluating VCP Phase 4 pivot setup THEN the system SHALL confirm price approaching the 10 to 20 EMA during the final contraction.
5. WHEN evaluating the pivot THEN the system SHALL require a tight closing pattern such as a 3-day tight close or an inside bar at the pivot.
6. WHEN a valid VCP is confirmed THEN the system SHALL compute the pivot price as the high of the pivot day or mother candle AND set the entry trigger as a buy above that high.
7. WHEN VCP detection completes for a stock THEN the system SHALL output pass or fail, number of contractions, contraction depths, volume-dry confirmation, pivot price, and base depth.
8. WHEN breakout is assessed THEN the system SHALL flag breakout when price closes above the pivot with volume expanding at least 1.5 times the average.

### Requirement 13: Stage 11 entry engine

**User Story:** As a trader, I want a stock promoted to a trade candidate only when every critical condition aligns, so that I avoid low-quality trades.

#### Acceptance Criteria
1. WHEN evaluating entry THEN the system SHALL require all of Stage-2 trend, top score, top sector, top industry, rising relative strength, VCP complete, price at or near pivot, and market regime of Bull or Recovery.
2. IF any critical condition fails THEN the system SHALL NOT produce a trade candidate for that stock AND SHALL record which condition failed.
3. WHEN all conditions pass THEN the stock SHALL be promoted to a trade candidate.

### Requirement 14: Stage 12 risk engine

**User Story:** As a trader, I want position sizing and risk computed automatically per candidate, so that I trade with discipline.

#### Acceptance Criteria
1. WHEN a trade candidate is produced THEN the system SHALL compute entry price at pivot, stop loss below the last contraction low or an ATR-based stop, and risk per share.
2. WHEN computing position size THEN the system SHALL use configurable total capital and risk-per-trade percentage.
3. WHEN computing exposure THEN the system SHALL report capital allocation per trade and total portfolio exposure across candidates.
4. IF computed risk per share is zero or negative THEN the system SHALL reject the candidate AND log the anomaly.

### Requirement 15: Stage 13 trade decision and confidence

**User Story:** As a trader, I want each candidate to carry a confidence rating with reasons, so that I can prioritize opportunities.

#### Acceptance Criteria
1. WHEN a trade candidate is finalized THEN the system SHALL assign a confidence percentage derived from the aligned factors.
2. WHEN presenting a candidate THEN the system SHALL list the satisfied reasons such as Stage 2, sector rank, industry rank, score rising, VCP, near pivot, volume dry, and accumulation likely.
3. WHEN candidates are ranked THEN they SHALL be ordered by confidence descending.

### Requirement 16: Stage 14 delivery via TradingView, Gmail, and Discord

**User Story:** As a trader, I want the daily output delivered as a TradingView-importable watchlist and a rich Gmail/Discord report, so that I can act quickly and set alerts.

#### Acceptance Criteria
1. WHEN delivery runs THEN the system SHALL generate a TradingView-importable symbol list in the form NSE:SYMBOL,NSE:SYMBOL with BSE prefixes where applicable.
2. WHEN delivery runs THEN the system SHALL send a Gmail report preserving the existing dashboard layout of market status, watchlist and universe size, top sectors, top industries, industry of the day, industry leaders, top focus stocks, and footer AND adding sections for trade candidates, emerging leaders, persistent leaders, sector rotation, industry rotation, weakening leaders, and the TradingView import line.
3. WHEN delivery runs THEN the system SHALL send a Discord message with the same content in the stakeholder's compact text style.
4. WHEN sending alerts THEN credentials such as the Gmail app password and Discord webhook URL SHALL be read from Secret Manager and never hardcoded.
5. IF Gmail or Discord delivery fails THEN the system SHALL retry AND on final failure log the error while still completing the rest of the run.
6. WHEN reports are generated THEN the universe size and watchlist size SHALL be reported as distinct values.
7. WHEN reports include trade recommendations THEN they SHALL include a disclaimer that the output is for research and education and not investment advice.

### Requirement 17: Configuration, security, and observability

**User Story:** As the operator, I want all thresholds configurable and secrets secured, so that I can tune the system safely.

#### Acceptance Criteria
1. WHEN the system needs tunable values such as liquidity thresholds, capital, risk percentage, VCP depth bands, and lookback windows THEN they SHALL be defined in configuration and not hardcoded in logic.
2. WHEN the system needs secrets THEN they SHALL be stored in Google Secret Manager and accessed via the VM service account.
3. WHEN the pipeline runs THEN it SHALL emit structured logs per stage with counts and timings.
4. WHEN infrastructure is provisioned THEN least-privilege IAM SHALL be used for the VM service account with only the BigQuery, Secret Manager, and logging permissions needed.
5. WHEN the VM is provisioned THEN it SHALL NOT expose any inbound network service and SHALL run as a batch job with no open ports.
