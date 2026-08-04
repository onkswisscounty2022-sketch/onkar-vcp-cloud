# Deploying ONKAR VCP to Cloud Run (Jobs)

This replaces the Compute Engine VM + systemd timer setup
(`README_DEPLOY.md`) with a **Cloud Run Job** triggered daily by **Cloud
Scheduler**. No VM to patch or pay for 24/7; you pay only for the ~minutes
the job actually runs each day.

Why a **Job** and not a **Service**: `run_daily.py` is a batch script that
runs once and exits (no HTTP server). Cloud Run Jobs are built exactly for
this — Cloud Run Services expect to answer HTTP requests.

Replace `YOUR_PROJECT_ID` throughout.

## Quick path: one script does all of this

Nothing is deployed automatically just by writing this code - unlike the
VM where you `scp`'d files onto a server that was already running, Cloud
Run has no persistent server. You (or a script) has to explicitly create
each resource once. `deploy/deploy.sh` below does steps 1-6 for you in a
single run and is safe to re-run (it skips/updates instead of failing if
something already exists):

```bash
# From Cloud Shell (https://shell.cloud.google.com) or any machine with
# gcloud installed and authenticated:
gcloud config set project YOUR_PROJECT_ID
cd "VCP STOCK FORMATION"
bash deploy/deploy.sh
```

It will prompt you once for the Gmail app password and Discord webhook URL
if those secrets don't exist yet. After it finishes, the job is created
and scheduled — no further manual steps needed. Read on if you want to
understand or customize what it's doing, or run steps individually.

## What changed vs the VM setup

- Added `Dockerfile` + `.dockerignore` at the repo root.
- No code changes were required. The pipeline already:
  - stores all durable state in BigQuery (not local disk)
  - reads secrets via `onkar_vcp/secrets.py` (Secret Manager, with env-var
    fallback for local dev)
  - writes only a scratch TradingView `.txt` file to `data_cache/`, which
    is disposable and fine to lose between runs
- The systemd `.service`/`.timer` files and `vm_setup.sh` are no longer
  needed if you migrate fully; keep them only if you want to run both in
  parallel during cutover.

## 1. Enable APIs

```bash
gcloud config set project YOUR_PROJECT_ID
gcloud services enable run.googleapis.com artifactregistry.googleapis.com \
  cloudscheduler.googleapis.com cloudbuild.googleapis.com \
  bigquery.googleapis.com secretmanager.googleapis.com logging.googleapis.com
```

## 2. Service account (same permissions as the VM used)

```bash
gcloud iam service-accounts create onkar-vcp-sa \
  --display-name="ONKAR VCP Cloud Run runner"

SA="onkar-vcp-sa@YOUR_PROJECT_ID.iam.gserviceaccount.com"

for role in roles/bigquery.dataEditor roles/bigquery.jobUser \
            roles/secretmanager.secretAccessor roles/logging.logWriter; do
  gcloud projects add-iam-policy-binding YOUR_PROJECT_ID \
    --member="serviceAccount:${SA}" --role="${role}"
done
```

## 3. Secrets (same as before, skip if already created)

```bash
printf '%s' "YOUR_GMAIL_APP_PASSWORD" | \
  gcloud secrets create gmail-app-password --data-file=-
printf '%s' "https://discord.com/api/webhooks/XXXX/YYYY" | \
  gcloud secrets create discord-webhook-url --data-file=-
```

## 4. Build and push the image

```bash
gcloud artifacts repositories create onkar-vcp-repo \
  --repository-format=docker --location=asia-south1

gcloud builds submit --tag \
  asia-south1-docker.pkg.dev/YOUR_PROJECT_ID/onkar-vcp-repo/onkar-vcp:latest .
```

## 5. Create the Cloud Run Job

```bash
gcloud run jobs create onkar-vcp-daily \
  --image=asia-south1-docker.pkg.dev/YOUR_PROJECT_ID/onkar-vcp-repo/onkar-vcp:latest \
  --region=asia-south1 \
  --service-account="${SA}" \
  --set-env-vars=GCP_PROJECT_ID=YOUR_PROJECT_ID \
  --max-retries=1 \
  --task-timeout=3600 \
  --memory=1Gi \
  --cpu=1
```

> `--max-retries=1` avoids double-running a failed pipeline (it already has
> its own retry/backoff for bhavcopy downloads). Bump `--memory` if you see
> OOM on large universes; 1Gi comfortably covers NSE+BSE + pandas indicator
> calcs at this data volume.

## 6. Schedule it: 20:00 IST daily via Cloud Scheduler

Cloud Scheduler needs a separate service account with permission to invoke
the job:

```bash
gcloud iam service-accounts create onkar-vcp-invoker

INVOKER="onkar-vcp-invoker@YOUR_PROJECT_ID.iam.gserviceaccount.com"

gcloud projects add-iam-policy-binding YOUR_PROJECT_ID \
  --member="serviceAccount:${INVOKER}" \
  --role="roles/run.invoker"

gcloud scheduler jobs create http onkar-vcp-daily-trigger \
  --location=asia-south1 \
  --schedule="0 20 * * *" \
  --time-zone="Asia/Kolkata" \
  --uri="https://asia-south1-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/YOUR_PROJECT_ID/jobs/onkar-vcp-daily:run" \
  --http-method=POST \
  --oauth-service-account-email="${INVOKER}"
```

The pipeline's own holiday/weekend check (`skip_on_holidays`,
`skip_on_weekends` in `config/settings.yaml`) still applies — the job runs
every day, the code decides whether there's anything to do.

## 7. Validate

```bash
# Run once manually
gcloud run jobs execute onkar-vcp-daily --region=asia-south1

# Watch logs
gcloud beta run jobs executions logs read \
  $(gcloud run jobs executions list --job=onkar-vcp-daily --region=asia-south1 \
      --limit=1 --format="value(name)") \
  --region=asia-south1

# Confirm the scheduler fired
gcloud scheduler jobs describe onkar-vcp-daily-trigger --location=asia-south1

# Inspect run history
bq query --use_legacy_sql=false \
  'SELECT * FROM `YOUR_PROJECT_ID.onkar_vcp.run_log` ORDER BY start_ts DESC LIMIT 5'
```

To run a specific historical date manually (e.g. backfill/replay):

```bash
gcloud run jobs execute onkar-vcp-daily --region=asia-south1 \
  --args="--date=2026-07-30"
```

## Security notes

- No inbound service, no open ports — same posture as the VM.
- Credentials come from the Job's attached service account (ADC).
- Secrets stay in Secret Manager only.

## Cost

Cloud Run Jobs are billed per-second of actual execution (CPU+memory while
running), with no charge while idle. For a ~5-10 minute daily batch job
this will cost a small fraction of an always-on `e2-small` VM. BigQuery
usage is unchanged from the VM setup.
