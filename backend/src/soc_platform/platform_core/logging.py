"""Structured-enough logging for v1. Full observability (Prometheus/Grafana) is
explicitly deferred to v2 (docs/architecture/01-system-architecture.md §5) — this
is the seam that decision left behind: plain, consistent stdout logging now,
upgradable to a structured JSON formatter later without touching call sites,
since every module logs via `logging.getLogger(__name__)` rather than print().
"""

from __future__ import annotations

import logging
import sys

from soc_platform.platform_core.config import get_settings


def configure_logging() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)-8s %(name)s :: %(message)s",
        stream=sys.stdout,
        force=True,  # re-configure cleanly even if something else called basicConfig first
    )
