"""Discord delivery via webhook (Requirements 16.3, 16.4, 16.5).

Posts the compact text report to a Discord webhook URL stored in Secret
Manager. Discord messages are limited to 2000 chars, so long reports are split
into multiple posts. Retries on failure; a final failure is logged but does not
abort the run.
"""

from __future__ import annotations

import time

import requests

from ..config import Settings
from ..logging_setup import get_logger
from ..secrets import get_secret

logger = get_logger("delivery.discord")

_MAX_LEN = 1900  # leave headroom under Discord's 2000 limit


def _chunk(text: str, size: int = _MAX_LEN) -> list[str]:
    """Split text into chunks under size bytes, always on line boundaries.
    Never splits a line — if a single line exceeds size it goes in its own chunk.
    """
    lines = text.split("\n")
    chunks: list[str] = []
    buf = ""
    for line in lines:
        line_with_nl = line + "\n"
        # If adding this line would exceed limit, flush current buffer first
        if buf and len(buf) + len(line_with_nl) > size:
            chunks.append(buf.rstrip("\n"))
            buf = ""
        buf += line_with_nl
    if buf.strip():
        chunks.append(buf.rstrip("\n"))
    return chunks


def send_discord(settings: Settings, text: str, retries: int = 3) -> bool:
    """Post the report to Discord. Returns True on success."""
    dl = settings.section("delivery")
    secret_name = dl.get("discord_webhook_secret", "discord-webhook-url")
    webhook = get_secret(settings.gcp_project_id, secret_name, env_fallback="DISCORD_WEBHOOK_URL")
    if not webhook:
        logger.error("discord webhook not configured; skipping")
        return False

    ok = True
    for part in _chunk(text):
        if not _post(webhook, part, retries):
            ok = False
    return ok


def _post(webhook: str, content: str, retries: int) -> bool:
    for attempt in range(1, retries + 1):
        try:
            resp = requests.post(webhook, json={"content": content}, timeout=30)
            if resp.status_code in (200, 204):
                return True
            raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        except Exception as exc:  # noqa: BLE001
            logger.warning("discord attempt %d/%d failed: %s", attempt, retries, exc)
            if attempt < retries:
                time.sleep(2 * attempt)
    logger.error("discord delivery failed after %d attempts", retries)
    return False
