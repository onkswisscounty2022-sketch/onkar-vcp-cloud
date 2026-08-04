"""Gmail delivery via SMTP (Requirements 16.2, 16.4, 16.5).

Sends the HTML dashboard using a Gmail app password stored in Secret Manager.
Retries on failure; a final failure is logged but does not abort the run
(the caller keeps going).
"""

from __future__ import annotations

import smtplib
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from ..config import Settings
from ..logging_setup import get_logger
from ..secrets import get_secret

logger = get_logger("delivery.gmail")

_SMTP_HOST = "smtp.gmail.com"
_SMTP_PORT = 587


def send_gmail(settings: Settings, subject: str, html_body: str, retries: int = 3) -> bool:
    """Send the HTML report. Returns True on success, False on final failure."""
    dl = settings.section("delivery")
    sender = dl.get("gmail_sender")
    recipient = dl.get("gmail_recipient")
    secret_name = dl.get("gmail_app_password_secret", "gmail-app-password")

    password = get_secret(settings.gcp_project_id, secret_name, env_fallback="GMAIL_APP_PASSWORD")
    if not password or not sender or not recipient:
        logger.error("gmail not configured (missing password/sender/recipient); skipping")
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    for attempt in range(1, retries + 1):
        try:
            with smtplib.SMTP(_SMTP_HOST, _SMTP_PORT, timeout=30) as server:
                server.starttls()
                server.login(sender, password)
                server.sendmail(sender, [recipient], msg.as_string())
            logger.info("gmail sent to %s", recipient)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("gmail attempt %d/%d failed: %s", attempt, retries, exc)
            if attempt < retries:
                time.sleep(2 * attempt)
    logger.error("gmail delivery failed after %d attempts", retries)
    return False
