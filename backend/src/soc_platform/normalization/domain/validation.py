"""Validation rules from docs/architecture/03-event-schemas.md §6, as pure
functions. Full pipeline enforcement (routing a failure to
`normalization.dlq`, counting unmapped-rate) is Module M17's job — this is
just the rule itself, independently testable without Kafka.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

# A normalized event's own `time` shouldn't be in the future beyond ordinary
# clock skew between hosts — protects correlation windows (M1 §3) from being
# corrupted by one source's malformed/unsynced clock.
MAX_CLOCK_SKEW = timedelta(minutes=5)

UNMAPPED_CLASS_NAME = "Unmapped"
UNMAPPED_CATEGORY = "Uncategorized"


def is_timestamp_valid(time: datetime, *, now: datetime | None = None) -> bool:
    reference = now or datetime.now(UTC)
    return time <= reference + MAX_CLOCK_SKEW
