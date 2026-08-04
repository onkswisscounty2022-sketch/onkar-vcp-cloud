"""Structured logging setup for the pipeline.

Provides a single ``configure_logging`` entrypoint and a ``stage_logger`` helper
so each stage emits consistent, structured log lines with counts and timings
(Requirement 17.3).
"""

from __future__ import annotations

import logging
import sys
import time
from contextlib import contextmanager
from typing import Iterator

_CONFIGURED = False


def configure_logging(level: str = "INFO") -> None:
    """Configure the root logger once with a structured, readable format."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced logger under the ``onkar_vcp`` tree."""
    return logging.getLogger(f"onkar_vcp.{name}")


@contextmanager
def stage_timer(logger: logging.Logger, stage: str) -> Iterator[dict]:
    """Context manager that logs stage start/end with elapsed time.

    Yields a mutable dict the caller can populate with counts, which are logged
    on successful completion. Re-raises any exception after logging failure.
    """
    metrics: dict = {}
    start = time.perf_counter()
    logger.info("stage=%s status=start", stage)
    try:
        yield metrics
    except Exception as exc:  # noqa: BLE001 - we log then re-raise
        elapsed = time.perf_counter() - start
        logger.error(
            "stage=%s status=failed elapsed=%.2fs error=%s",
            stage,
            elapsed,
            exc,
        )
        raise
    else:
        elapsed = time.perf_counter() - start
        detail = " ".join(f"{k}={v}" for k, v in metrics.items())
        logger.info(
            "stage=%s status=done elapsed=%.2fs %s", stage, elapsed, detail
        )
