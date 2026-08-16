"""The normalization use case: given a `RawEvent`, persist it, map it,
validate it, dedup it, and — on success — persist + publish the resulting
`NormalizedEvent`. Depends only on ports (never concrete Kafka/Postgres
classes — see the various `domain/ports.py` files), so it's testable with
fakes and has no idea Kafka or Postgres exist. Module M17's live consumer
(`interfaces/workers/normalization_main.py`) is what wires this to the real
infrastructure and calls `process()` once per message off the 8 `raw.*`
topics.

Every raw event is persisted exactly once, mapping outcome notwithstanding —
`docs/architecture/04-postgres-schema.md §3`'s "any downstream question...
never requires replaying Kafka" promise applies even to events that end up
in the DLQ.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from soc_platform.events.domain.ports import NormalizedEventRepository, RawEventRepository
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.normalization.application.registry import MapperRegistry, UnregisteredMapperError
from soc_platform.normalization.domain.ports import DlqPublisher, NormalizedEventPublisher
from soc_platform.normalization.domain.validation import is_timestamp_valid


class PipelineOutcome(StrEnum):
    NORMALIZED = "normalized"  # mapped, validated, unique — persisted + published
    DEDUPED = "deduped"  # mapped + validated, but dedup_key collided — dropped, counted
    DLQ = "dlq"  # mapping raised, or the mapped event failed validation


@dataclass(frozen=True, slots=True)
class PipelineResult:
    outcome: PipelineOutcome
    reason: str | None = None


class NormalizationPipeline:
    def __init__(
        self,
        mapper_registry: MapperRegistry,
        raw_event_repository: RawEventRepository,
        normalized_event_repository: NormalizedEventRepository,
        normalized_event_publisher: NormalizedEventPublisher,
        dlq_publisher: DlqPublisher,
    ) -> None:
        self._mapper_registry = mapper_registry
        self._raw_repo = raw_event_repository
        self._normalized_repo = normalized_event_repository
        self._normalized_publisher = normalized_event_publisher
        self._dlq_publisher = dlq_publisher

    async def process(self, raw_event: RawEvent) -> PipelineResult:
        await self._raw_repo.save(raw_event)

        try:
            mapper = self._mapper_registry.get(raw_event.source_type)
            normalized_event = mapper.map(raw_event)
        except UnregisteredMapperError:
            # Not a malformed-event problem — a genuinely new source with no
            # mapper yet isn't something the DLQ's "fix the payload and
            # replay" workflow can help with. Re-raise so the consumer loop
            # treats it as the operational error it actually is.
            raise
        except Exception as exc:  # noqa: BLE001 — any mapper failure is a DLQ case by design
            reason = f"mapping raised {type(exc).__name__}: {exc}"
            await self._dlq_publisher.publish(raw_event, reason)
            return PipelineResult(PipelineOutcome.DLQ, reason)

        if not is_timestamp_valid(normalized_event.time):
            reason = "event time is beyond the allowed clock-skew tolerance"
            await self._dlq_publisher.publish(raw_event, reason)
            return PipelineResult(PipelineOutcome.DLQ, reason)

        inserted = await self._normalized_repo.save(normalized_event)
        if not inserted:
            return PipelineResult(PipelineOutcome.DEDUPED, "dedup_key collision")

        await self._normalized_publisher.publish(normalized_event)
        return PipelineResult(PipelineOutcome.NORMALIZED)
