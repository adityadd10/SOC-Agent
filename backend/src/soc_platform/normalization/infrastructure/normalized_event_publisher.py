"""The only concrete `NormalizedEventPublisher` (domain/ports.py) in v1.
Publishes to `normalized.events`, keyed by `actor.user_id` (falling back to
`device.hostname`, then unkeyed) — matches
docs/architecture/07-kafka-api-contract.md §1's "preserves per-entity
ordering into Context Engine" key rule exactly.
"""

from __future__ import annotations

import json

from aiokafka import AIOKafkaProducer

from soc_platform.events.domain.normalized_event import NormalizedEvent

NORMALIZED_TOPIC = "normalized.events"


class KafkaNormalizedEventPublisher:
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

    async def publish(self, normalized_event: NormalizedEvent) -> None:
        if self._producer is None:
            raise RuntimeError(
                "KafkaNormalizedEventPublisher.start() must be called before publish()"
            )
        key = normalized_event.actor.user_id or (
            normalized_event.device.hostname if normalized_event.device is not None else None
        )
        await self._producer.send_and_wait(
            topic=NORMALIZED_TOPIC,
            value=normalized_event.to_dict(),
            key=key,
        )

    async def __aenter__(self) -> KafkaNormalizedEventPublisher:
        await self.start()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.stop()
