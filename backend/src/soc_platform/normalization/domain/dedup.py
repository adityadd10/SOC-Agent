"""Dedup key formula, exactly as fixed in docs/architecture/03-event-schemas.md
§2: sha256(source_type + entity_id + action + timestamp_bucket), timestamp
floored to a 1-second bucket. Pure function — no framework, no I/O — the
actual dedup *enforcement* (the unique index / drop-on-collision behavior) is
Module M17's job against a live Postgres/Kafka pipeline; this only computes
the key.
"""

from __future__ import annotations

import hashlib
from datetime import datetime

from soc_platform.events.domain.source_type import SourceType


def compute_dedup_key(
    source_type: SourceType,
    entity_id: str,
    action: str,
    timestamp: datetime,
) -> str:
    """`entity_id` is whatever the mapper extracted as the primary
    actor/resource for this event (M3 §2) — e.g. an IAM ARN, a
    `host + process` pair, a username. `action` is the normalized
    `activity_name` the same mapper assigned. `timestamp` is the event's own
    native time, not `ingested_at` — two deliveries of the same event should
    dedup even if they were ingested at different moments.
    """
    bucket = timestamp.replace(microsecond=0).isoformat()
    raw = f"{source_type.value}|{entity_id}|{action}|{bucket}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
