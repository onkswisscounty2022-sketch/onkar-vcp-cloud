# Deploying ONKAR VCP Momentum System to Google Cloud

This guide sets up the system as a daily batch job on a Compute Engine VM that
runs at 20:00 IST, stores data in BigQuery, and reads secrets from Secret
Manager. Commands assume the `gcloud` CLI is installed and authenticated.

Replace `YOUR_PROJECT_ID` throughout, and set it in `config/settings.yaml`.

## 1. Enable APIs

```bash
gcloud config set project YOUR_PROJECT_ID
gcloud services enable compute.googleapis.com bigquery.googleapis.com \
  secretmanager.googleapis.com logging.googleapis.com
```

## 2. Create a least-privilege service account

```bash
gcloud iam service-accounts create onkar-vcp-sa \
  --display-name="ONKAR VCP runner"

SA="onkar-vcp-sa@YOUR_PROJECT_ID.iam.gserviceaccount.com"

for role in roles/bigquery.dataEditor roles/bigquery.jobUser \
            roles/secretmanager.secretAccessor roles/logging.logWriter; do
  gcloud projects add-iam-policy-binding YOUR_PROJECT_ID \
    --member="serviceAccount:${SA}" --role="${role}"
done
```

## 3. Store secrets (Gmail app password + Discord webhook)

Create a Gmail **app password** (Google Account → Security → 2-Step
Verification → App passwords) and a Discord **webhook URL** (Server Settings →
Integrations → Webhooks).

```bash
printf '%s' "YOUR_GMAIL_APP_PASSWORD" | \
  gcloud secrets create gmail-app-password --data-file=-
printf '%s' "https://discord.com/api/webhooks/XXXX/YYYY" | \
  gcloud secrets create discord-webhook-url --data-file=-
```

## 4. Create the VM (no public service, small instance)

```bash
gcloud compute instances create onkar-vcp-vm \
  --zone=asia-south1-a \
  --machine-type=e2-small \
  --image-family=debian-12 --image-project=debian-cloud \
  --service-account="${SA}" \
  --scopes=cloud-platform \
  --no-address        # optional: no external IP; use IAP/Cloud NAT for egress
```

> If you use `--no-address`, configure Cloud NAT so the VM can reach the NSE/BSE
> bhavcopy endpoints. For a first setup, you may omit `--no-address` to give the
> VM egress via an ephemeral external IP.

## 5. Copy the code and run setup

```bash
gcloud compute scp --recurse . onkar-vcp-vm:/tmp/onkar-vcp --zone=asia-south1-a
gcloud compute ssh onkar-vcp-vm --zone=asia-south1-a --command \
  "sudo mv /tmp/onkar-vcp /opt/onkar-vcp && sudo bash /opt/onkar-vcp/deploy/vm_setup.sh"
```

`vm_setup.sh` sets the IST timezone, installs Python + deps, seeds the 6-month
backfill, and enables the 20:00 IST timer.

## 6. Validate

```bash
# Run once manually and watch logs
gcloud compute ssh onkar-vcp-vm --zone=asia-south1-a --command \
  "sudo -u onkar /opt/onkar-vcp/.venv/bin/python /opt/onkar-vcp/scripts/run_daily.py"

# Check the timer
gcloud compute ssh onkar-vcp-vm --zone=asia-south1-a --command \
  "systemctl list-timers onkar-vcp.timer --no-pager"

# Inspect run history in BigQuery
bq query --use_legacy_sql=false \
  'SELECT * FROM `YOUR_PROJECT_ID.onkar_vcp.run_log` ORDER BY start_ts DESC LIMIT 5'
```

## Security notes
- The VM runs no inbound service and opens no ports (batch job only).
- Credentials are provided by the attached service account (ADC) — no key files.
- Secrets live only in Secret Manager, never in the repo or on disk.

## Cost
- `e2-small` always-on is roughly a few hundred INR/month; BigQuery at this data
  volume typically stays within the free tier. Comfortably within the available
  credit. To trim further later, stop the VM after each run and start it via
  Cloud Scheduler + the Compute API (optional; not part of v1).
