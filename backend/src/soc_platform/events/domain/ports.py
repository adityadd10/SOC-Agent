"""Persistence ports for the two event tables fixed in
docs/architecture/04-postgres-schema.md §3 — `raw_events` and
`normalized_events`. Live here (not in normalization/domain/) because both
tables store `events/domain/` types and persisting a `RawEvent`/
`NormalizedEvent` isn't inherently a normalization-pipeline concern, even
though Module M17's pipeline is v1's only caller. A later module (e.g. a
direct-ingestion path that skips Kafka) could depend on these same ports
without depending on anything normalization-specific.
"""

from __future__ import annotations

from typing import Protocol

from soc_platform.events.domain.normalized_event import NormalizedEvent
from soc_platform.events.domain.raw_event import RawEvent


class RawEventRepository(Protocol):
    async def save(self, raw_event: RawEvent) -> None:
        """Persists a full-fidelity copy of `raw_event`. Idempotent on
        `RawEvent.event_id` (the table's PK) — a redelivered message with an
        offset that was never committed must not raise.
        """
        ...


class NormalizedEventRepository(Protocol):
    async def save(self, normalized_event: NormalizedEvent) -> bool:
        """Persists `normalized_event`. Returns `True` if a new row was
        inserted, `False` if `dedup_key` collided with an existing row (the
        drop *is* the dedup enforcement mechanism —
        docs/architecture/04-postgres-schema.md §3's unique index — and the
        caller is expected to count the `False` case rather than treat it as
        an error, per docs/architecture/03-event-schemas.md §6).
        """
        ...

    async def list_recent(self, limit: int) -> tuple[NormalizedEvent, ...]:
        """Reads real events back as domain objects (Module M20's Context
        Engine demo, and eventually the M32 Alert Stream / M24 agents) —
        the inverse of `save()`, most-recent-first.
        """
        ...
