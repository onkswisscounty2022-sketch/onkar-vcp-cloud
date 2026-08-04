# ONKAR VCP Momentum System - Cloud Run Job image
#
# This runs scripts/run_daily.py as a one-shot batch job (replaces the
# systemd timer on the old Compute Engine VM). Credentials come from the
# Cloud Run Job's attached runtime service account (ADC) - no key files.

FROM python:3.11-slim

WORKDIR /app

# ca-certificates: needed for HTTPS calls to NSE/BSE bhavcopy + Google APIs
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PYTHONUNBUFFERED=1 \
    TZ=Asia/Kolkata

# Cloud Run Jobs run this container to completion and record its exit code.
# Override with --args="--date=YYYY-MM-DD" per execution if you need a
# specific trading day (e.g. backfill/replay).
ENTRYPOINT ["python", "scripts/run_daily.py"]
