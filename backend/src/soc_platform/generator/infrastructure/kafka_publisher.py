"""The only concrete `RawEventPublisher` (domain/ports.py) in v1. Publishes to
`raw.<source_type>` (docs/architecture/07-kafka-api-contract.md §1), keyed by
`RawEvent.partition_key` when a generator has set one, else left to aiokafka's
default partitioner (round-robin) — matching the "actor id if extractable,
else round-robin" rule from that same doc section.
"""

from __future__ import annotations

import json

from aiokafka import AIOKafkaProducer

from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.generator.domain.ports import RawEventPublisher


class KafkaRawEventPublisher(RawEventPublisher):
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

    async def publish(self, event: RawEvent) -> None:
        if self._producer is None:
            raise RuntimeError("KafkaRawEventPublisher.start() must be called before publish()")
        await self._producer.send_and_wait(
            topic=event.source_type.topic_name,
            value=event.to_envelope_dict(),
            key=event.partition_key,
        )

    async def __aenter__(self) -> KafkaRawEventPublisher:
        await self.start()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.stop()
