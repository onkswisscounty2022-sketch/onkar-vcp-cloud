"""
Tags outgoing Discord posts and Gmail subjects with their execution origin
(VM vs Cloud Run Job) so you can tell them apart while both run side by side
during migration.

Cloud Run automatically injects CLOUD_RUN_JOB into every Job container - see
the container runtime contract: https://cloud.google.com/run/docs/container-contract
That variable is absent on the VM or when running locally, so detection
needs no manual configuration.
"""
import os

SOURCE_TAG = "☁️ Cloud Run" if os.environ.get("CLOUD_RUN_JOB") else "🖥️ VM"
