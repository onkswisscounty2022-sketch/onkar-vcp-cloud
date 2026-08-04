"""Secret Manager access (Requirement 17.2).

Reads secrets (Gmail app password, Discord webhook URL) from Google Secret
Manager using the VM's service account. Falls back to environment variables
for local/dev use so nothing sensitive is ever committed to the repo.
"""

from __future__ import annotations

import os

from .logging_setup import get_logger

logger = get_logger("secrets")


def get_secret(project_id: str, secret_name: str, env_fallback: str | None = None) -> str | None:
    """Return the latest version of a secret.

    Tries Secret Manager first; if unavailable, falls back to an environment
    variable (``env_fallback`` or the upper-cased secret name).
    """
    try:
        from google.cloud import secretmanager

        client = secretmanager.SecretManagerServiceClient()
        name = f"projects/{project_id}/secrets/{secret_name}/versions/latest"
        response = client.access_secret_version(request={"name": name})
        return response.payload.data.decode("utf-8")
    except Exception as exc:  # noqa: BLE001 - fall back gracefully
        env_key = env_fallback or secret_name.replace("-", "_").upper()
        val = os.environ.get(env_key)
        if val:
            logger.warning("secret '%s' from env fallback %s", secret_name, env_key)
            return val
        logger.error("could not resolve secret '%s' (%s) and no env fallback", secret_name, exc)
        return None
