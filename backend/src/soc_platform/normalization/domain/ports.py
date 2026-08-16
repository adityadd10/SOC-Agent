"""SourceMapper port — the interface every per-source OCSF mapper
(normalization/infrastructure/) implements, per
docs/architecture/02-folder-structure.md §3's dependency direction rule.

Mapping always succeeds — a genuinely unrecognized event within a known
source routes to the "Unmapped" bucket (validation.py's UNMAPPED_CLASS_NAME)
rather than raising, per docs/architecture/03-event-schemas.md §6. A mapper
only raises for something structurally broken (e.g. an unparseable
timestamp) that Module M17's pipeline is meant to catch and route to
`normalization.dlq`.
"""

from __future__ import annotations

from typing import Protocol

from soc_platform.events.domain.normalized_event import NormalizedEvent
from soc_platform.events.domain.raw_event import RawEvent


class SourceMapper(Protocol):
    def map(self, raw_event: RawEvent) -> NormalizedEvent: ...


class NormalizedEventPublisher(Protocol):
    """Publishes a successfully mapped, validated, non-duplicate event onto
    `normalized.events` (docs/architecture/07-kafka-api-contract.md §1) — the
    pipeline's success exit, consumed uniformly by the Context Engine (Layer
    4) regardless of which of the 8 sources it originated from.
    """

    async def publish(self, normalized_event: NormalizedEvent) -> None: ...


class DlqPublisher(Protocol):
    """Publishes a raw event that failed mapping or validation onto
    `normalization.dlq`, with the failure reason attached — the pipeline's
    failure exit, so "nothing meaningful gets silently dropped" (M1 §1)
    applies to malformed events too, not just suppressed-but-valid ones
    (docs/architecture/07-kafka-api-contract.md §1).
    """

    async def publish(self, raw_event: RawEvent, reason: str) -> None: ...
