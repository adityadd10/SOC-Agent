"""The RawEvent envelope, exactly as specified in
docs/architecture/03-event-schemas.md §1. A general Layer 1/2 contract, not a
generator-specific type — in v1 the synthetic generator (M13/M14) is the only
producer, but Normalization (Layer 3, M16/M17) consumes this shape regardless
of what produced it, which is why it lives in `events/domain/` rather than
`generator/domain/`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.source_type import SourceType
from soc_platform.shared_kernel.domain.value_objects import DomainValueError


@dataclass(frozen=True, slots=True)
class RawEvent:
    source_type: SourceType
    raw_payload: dict
    ground_truth: GroundTruth | None = None
    event_id: uuid.UUID = field(default_factory=uuid.uuid4)
    ingestion_ts: datetime = field(default_factory=lambda: datetime.now(UTC))
    # Extracted actor/entity id, if the generator producing this event can
    # cheaply determine one — used as the Kafka partition key
    # (docs/architecture/07-kafka-api-contract.md §1). None means "let Kafka's
    # default partitioner round-robin it," which is what happens until M13/M14
    # generators start populating this from their (still-to-be-written) payloads.
    partition_key: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.raw_payload, dict) or not self.raw_payload:
            raise DomainValueError("RawEvent.raw_payload must be a non-empty dict")

    def to_envelope_dict(self) -> dict:
        """Exact wire shape from docs/architecture/03-event-schemas.md §1 —
        this is what actually gets JSON-serialized onto the Kafka topic.
        """
        return {
            "event_id": str(self.event_id),
            "source_type": self.source_type.value,
            "ingestion_ts": self.ingestion_ts.isoformat(),
            "raw_payload": self.raw_payload,
            "_synthetic_ground_truth": (
                self.ground_truth.to_payload() if self.ground_truth is not None else None
            ),
        }

    @classmethod
    def from_envelope_dict(cls, envelope: dict) -> RawEvent:
        """Inverse of `to_envelope_dict()` — reconstructs a `RawEvent` from
        the exact JSON a `raw.*` topic delivers (Module M17's normalization
        consumer). `partition_key` is deliberately not round-tripped: it was
        only ever a Kafka producer hint (§ this class's own docstring), never
        part of the event's own identity or content.
        """
        gt_payload = envelope.get("_synthetic_ground_truth")
        return cls(
            source_type=SourceType(envelope["source_type"]),
            raw_payload=envelope["raw_payload"],
            ground_truth=GroundTruth.from_payload(gt_payload) if gt_payload is not None else None,
            event_id=uuid.UUID(envelope["event_id"]),
            ingestion_ts=datetime.fromisoformat(envelope["ingestion_ts"]),
        )
