"""The only concrete `DlqPublisher` (domain/ports.py) in v1. Publishes to
`normalization.dlq`, keyed by `source_type`
(docs/architecture/07-kafka-api-contract.md §1) — the original raw envelope
plus the failure reason, so a human can inspect *why* an event never reached
`normalized.events` without needing to reproduce the failure.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from aiokafka import AIOKafkaProducer

from soc_platform.events.domain.raw_event import RawEvent

DLQ_TOPIC = "normalization.dlq"


class KafkaDlqPublisher:
    def __init__(self, bootstrap_servers: str) -> None:
        self._bootstrap_servers = bootstrap_servers
        self._producer: AIOKafkaProducer | None = None

    async def start(self) -> None:
        self._producer = AIOKafkaProducer(
            bootstrap_servers=self._bootstrap_servers,
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
            key_serializer=lambda k: k.encode("utf-8") if k is not None else None,
        )
        await self._producer.start()

    async def stop(self) -> None:
        if self._producer is not None:
            await self._producer.stop()
            self._producer = None

    async def publish(self, raw_event: RawEvent, reason: str) -> None:
        if self._producer is None:
            raise RuntimeError("KafkaDlqPublisher.start() must be called before publish()")
        await self._producer.send_and_wait(
            topic=DLQ_TOPIC,
            value={
                "reason": reason,
                "failed_at": datetime.now(UTC).isoformat(),
                "raw_event": raw_event.to_envelope_dict(),
            },
            key=raw_event.source_type.value,
        )

    async def __aenter__(self) -> KafkaDlqPublisher:
        await self.start()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.stop()
