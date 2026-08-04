# ONKAR VCP Momentum System

An automated end-of-day swing-trading decision engine for the Indian equity
market (NSE primary, BSE secondary). It runs once per trading day at 20:00 IST
on a Google Cloud Compute Engine VM, executing a 14-stage funnel: ingest EOD
bhavcopy → filter universe → score & rank → Top-100 watchlist →
stock/sector/industry/market intelligence → persist daily snapshots (BigQuery)
→ historical momentum intelligence → VCP detection → entry & risk engines →
confidence-rated candidates → deliver a TradingView watchlist plus Gmail and
Discord reports.

The scanner does not place trades. It produces a ranked, explained shortlist;
you set breakout alerts in TradingView and decide manually.

## Status

Built from the spec in `.kiro/specs/onkar-vcp-momentum-system/`
(`requirements.md`, `design.md`, `tasks.md`). Implementation is in progress,
task by task.

## Project layout

```
config/            settings.yaml (all tunables) + holidays.yaml
onkar_vcp/         Python package
  config.py        config loading + validation
  logging_setup.py structured logging
  data/            bhavcopy ingest, universe, validation
  indicators.py    EMA/ROC/ATR/52w-high/RS
  stages/          Stages 1-13
  delivery/        TradingView, Gmail, Discord (Stage 14)
  storage/         BigQuery schema + idempotent writes
scripts/           run_daily.py, init_backfill.py
deploy/            VM setup, systemd service + timer
tests/             unit & integration tests
```

## Local setup

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
```

## Configuration

Edit `config/settings.yaml`:
- `project.gcp_project_id` — your GCP project id
- `risk.total_capital`, `risk.risk_per_trade_pct` — your capital and risk
- benchmarks: NIFTY 500 for Relative Strength, NIFTY 50 for market regime
- VCP bands, scoring weights, universe filters — all tunable here

Update `config/holidays.yaml` yearly from the official NSE holiday calendar.

## Running tests

```bash
pytest -q
```

## Data & benchmarks

- Data source: free official NSE/BSE EOD bhavcopy (daily + 6-month backfill).
- Relative Strength benchmark: NIFTY 500. Market-regime benchmark: NIFTY 50.

## Disclaimer

For research/education only. Not investment advice. Verify before trading.
