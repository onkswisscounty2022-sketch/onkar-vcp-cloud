#!/usr/bin/env bash
#
# ONKAR VCP - one-shot Cloud Run deployment.
#
# Does everything README_CLOUD_RUN.md describes manually: enables APIs,
# creates the service accounts, builds+pushes the image, creates the Cloud
# Run Job, and wires up the daily Cloud Scheduler trigger. Safe to re-run -
# every step is idempotent (skips/updates instead of failing if the
# resource already exists).
#
# Run this from Cloud Shell (https://shell.cloud.google.com) or any machine
# with `gcloud` installed and authenticated (`gcloud auth login`).
#
# Usage:
#   cd "VCP STOCK FORMATION"
#   bash deploy/deploy.sh
#
set -euo pipefail

# ─── Config - edit these or export as env vars before running ──────────────
PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
REGION="${REGION:-asia-south1}"
REPO="${REPO:-onkar-vcp-repo}"
IMAGE_NAME="${IMAGE_NAME:-onkar-vcp}"
JOB_NAME="${JOB_NAME:-onkar-vcp-daily}"
SA_NAME="${SA_NAME:-onkar-vcp-sa}"
INVOKER_SA_NAME="${INVOKER_SA_NAME:-onkar-vcp-invoker}"
SCHEDULE="${SCHEDULE:-0 20 * * *}"          # 20:00 IST daily
TIME_ZONE="${TIME_ZONE:-Asia/Kolkata}"

if [[ -z "$PROJECT_ID" ]]; then
  echo "ERROR: no project set. Run: gcloud config set project YOUR_PROJECT_ID"
  exit 1
fi

echo "== Deploying ONKAR VCP to Cloud Run =="
echo "Project: $PROJECT_ID | Region: $REGION"
echo

gcloud config set project "$PROJECT_ID" >/dev/null

# ─── 0. Self-heal: some orgs disable automatic IAM grants for default
# service agents (secure-by-default policy). Cloud Build then can't read
# its own upload from the staging bucket. The deployer already holds
# Project IAM Admin, so it can grant this itself - no manual console step.
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"
COMPUTE_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${COMPUTE_SA}" --role="roles/storage.objectViewer" --quiet >/dev/null
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${COMPUTE_SA}" --role="roles/logging.logWriter" --quiet >/dev/null

# ─── 1. Enable required APIs (no-op if already enabled) ────────────────────
echo "-- Enabling APIs --"
gcloud services enable run.googleapis.com artifactregistry.googleapis.com \
  cloudscheduler.googleapis.com cloudbuild.googleapis.com \
  bigquery.googleapis.com secretmanager.googleapis.com logging.googleapis.com \
  --quiet

# ─── 2. Service account for the Job (BigQuery + Secret Manager access) ────
SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
echo "-- Service account: $SA_EMAIL --"
if ! gcloud iam service-accounts describe "$SA_EMAIL" >/dev/null 2>&1; then
  gcloud iam service-accounts create "$SA_NAME" --display-name="ONKAR VCP Cloud Run runner"
else
  echo "   already exists, skipping create"
fi
for role in roles/bigquery.dataEditor roles/bigquery.jobUser \
            roles/secretmanager.secretAccessor roles/logging.logWriter; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:${SA_EMAIL}" --role="${role}" --quiet >/dev/null
done

# ─── 3. Secrets - prompt only if missing ────────────────────────────────────
echo "-- Secrets --"
ensure_secret() {
  local name="$1" prompt="$2"
  if gcloud secrets describe "$name" >/dev/null 2>&1; then
    echo "   $name already exists, skipping"
  else
    local env_name="${3:-}"
    val="${!env_name:-}"
    if [[ -z "$val" ]]; then
      read -rsp "   Enter value for secret '$name' ($prompt): " val
      echo
    else
      echo "   using ${env_name} from the deployment environment"
    fi
    printf '%s' "$val" | gcloud secrets create "$name" --data-file=-
  fi
}
ensure_secret "gmail-app-password" "Gmail app password"
ensure_secret "discord-webhook-url" "Discord webhook URL for reports"

# ─── 4. Artifact Registry repo ──────────────────────────────────────────────
echo "-- Artifact Registry repo: $REPO --"
if ! gcloud artifacts repositories describe "$REPO" --location="$REGION" >/dev/null 2>&1; then
  gcloud artifacts repositories create "$REPO" \
    --repository-format=docker --location="$REGION"
else
  echo "   already exists, skipping create"
fi

# ─── 5. Build and push the image ────────────────────────────────────────────
IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO}/${IMAGE_NAME}:latest"
echo "-- Building image: $IMAGE --"
gcloud builds submit --tag "$IMAGE" "$(dirname "$0")/.."

# ─── 6. Create or update the Cloud Run Job ──────────────────────────────────
echo "-- Cloud Run Job: $JOB_NAME --"
if gcloud run jobs describe "$JOB_NAME" --region="$REGION" >/dev/null 2>&1; then
  gcloud run jobs update "$JOB_NAME" \
    --image="$IMAGE" --region="$REGION" --service-account="$SA_EMAIL" \
    --set-env-vars="GCP_PROJECT_ID=${PROJECT_ID}" \
    --max-retries=1 --task-timeout=3600 --memory=1Gi --cpu=1
else
  gcloud run jobs create "$JOB_NAME" \
    --image="$IMAGE" --region="$REGION" --service-account="$SA_EMAIL" \
    --set-env-vars="GCP_PROJECT_ID=${PROJECT_ID}" \
    --max-retries=1 --task-timeout=3600 --memory=1Gi --cpu=1
fi

# ─── 7. Invoker service account + Cloud Scheduler trigger ──────────────────
INVOKER_EMAIL="${INVOKER_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
echo "-- Scheduler invoker: $INVOKER_EMAIL --"
if ! gcloud iam service-accounts describe "$INVOKER_EMAIL" >/dev/null 2>&1; then
  gcloud iam service-accounts create "$INVOKER_SA_NAME" --display-name="ONKAR VCP Scheduler invoker"
else
  echo "   already exists, skipping create"
fi
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${INVOKER_EMAIL}" --role="roles/run.invoker" --quiet >/dev/null

SCHEDULER_URI="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT_ID}/jobs/${JOB_NAME}:run"
SCHEDULER_JOB="${JOB_NAME}-trigger"
echo "-- Cloud Scheduler: $SCHEDULER_JOB ($SCHEDULE $TIME_ZONE) --"
if gcloud scheduler jobs describe "$SCHEDULER_JOB" --location="$REGION" >/dev/null 2>&1; then
  gcloud scheduler jobs update http "$SCHEDULER_JOB" \
    --location="$REGION" --schedule="$SCHEDULE" --time-zone="$TIME_ZONE" \
    --uri="$SCHEDULER_URI" --http-method=POST \
    --oauth-service-account-email="$INVOKER_EMAIL"
else
  gcloud scheduler jobs create http "$SCHEDULER_JOB" \
    --location="$REGION" --schedule="$SCHEDULE" --time-zone="$TIME_ZONE" \
    --uri="$SCHEDULER_URI" --http-method=POST \
    --oauth-service-account-email="$INVOKER_EMAIL"
fi

echo
echo "== Done =="
echo "Run once manually to test:  gcloud run jobs execute $JOB_NAME --region=$REGION"
echo "Scheduled to run daily at $SCHEDULE ($TIME_ZONE)."
