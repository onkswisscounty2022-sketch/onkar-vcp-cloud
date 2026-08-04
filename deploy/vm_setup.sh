#!/usr/bin/env bash
#
# ONKAR VCP Momentum System - Compute Engine VM provisioning.
#
# Run this ONCE on a fresh Debian/Ubuntu GCE VM (as a sudo-capable user).
# It installs Python, creates a dedicated service user, sets the IST timezone,
# installs dependencies, and enables the daily systemd timer (20:00 IST).
#
# Prerequisites:
#   - VM created with a service account that has:
#       roles/bigquery.dataEditor, roles/bigquery.jobUser,
#       roles/secretmanager.secretAccessor, roles/logging.logWriter
#   - Project code copied to /opt/onkar-vcp (e.g. via `gcloud compute scp` or git)
#
set -euo pipefail

APP_DIR=/opt/onkar-vcp
APP_USER=onkar

echo "==> Setting timezone to Asia/Kolkata"
sudo timedatectl set-timezone Asia/Kolkata

echo "==> Installing Python and tooling"
sudo apt-get update -y
sudo apt-get install -y python3 python3-venv python3-pip git

echo "==> Creating service user '${APP_USER}'"
if ! id -u "${APP_USER}" >/dev/null 2>&1; then
  sudo useradd --system --create-home --shell /usr/sbin/nologin "${APP_USER}"
fi

echo "==> Preparing app directory ${APP_DIR}"
sudo mkdir -p "${APP_DIR}"
sudo chown -R "${APP_USER}:${APP_USER}" "${APP_DIR}"

echo "==> Creating virtualenv and installing requirements"
sudo -u "${APP_USER}" python3 -m venv "${APP_DIR}/.venv"
sudo -u "${APP_USER}" "${APP_DIR}/.venv/bin/pip" install --upgrade pip
sudo -u "${APP_USER}" "${APP_DIR}/.venv/bin/pip" install -r "${APP_DIR}/requirements.txt"

echo "==> Initializing BigQuery dataset/tables and 6-month backfill"
sudo -u "${APP_USER}" "${APP_DIR}/.venv/bin/python" "${APP_DIR}/scripts/init_backfill.py" || \
  echo "backfill returned non-zero (check logs / bhavcopy URLs) - continuing"

echo "==> Installing systemd service and timer"
sudo cp "${APP_DIR}/deploy/onkar-vcp.service" /etc/systemd/system/
sudo cp "${APP_DIR}/deploy/onkar-vcp.timer" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now onkar-vcp.timer

echo "==> Done. Timer status:"
systemctl list-timers onkar-vcp.timer --no-pager || true
echo "Run once manually with:"
echo "  sudo -u ${APP_USER} ${APP_DIR}/.venv/bin/python ${APP_DIR}/scripts/run_daily.py"
