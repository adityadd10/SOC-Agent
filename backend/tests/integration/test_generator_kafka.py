"""Requires the live M8 infra stack (Kafka specifically) — belongs in
tests/integration/, not beside the generator's pure unit tests, per
docs/architecture/02-folder-structure.md §5.

Publishes real events through the real KafkaRawEventPublisher onto the real
`raw.aws_cloudtrail` topic (docs/architecture/07-kafka-api-contract.md §1),
then reads them back with an independent aiokafka consumer and checks the wire
format round-trips exactly — proving the plumbing works, not just that the
publisher's Python code runs without raising.
"""

import asyncio
import json
import uuid

import pytest
from aiokafka import AIOKafkaConsumer

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.infrastructure.kafka_publisher import KafkaRawEventPublisher
from soc_platform.platform_core.config import get_settings


@pytest.mark.asyncio
async def test_published_events_round_trip_through_real_kafka() -> None:
    settings = get_settings()
    # Unique per test run so this passes regardless of whatever else has ever
    # landed on raw.aws_cloudtrail (this test's own past runs, future M13
    # generator output, ...) — filter by this marker rather than relying on
    # the topic being empty or on fragile consumer-offset timing.
    marker = str(uuid.uuid4())

    events = [
        RawEvent(
            source_type=SourceType.AWS_CLOUDTRAIL,
            raw_payload={"eventName": "ConsoleLogin", "_test_marker": marker, "seq": i},
            ground_truth=GroundTruth(
                is_malicious=(i == 2),
                behavior_class=BehaviorClass.MALICIOUS if i == 2 else BehaviorClass.NORMAL,
                attack_technique="T1078" if i == 2 else None,
            ),
            partition_key=f"user-{i}",
        )
        for i in range(3)
    ]

    async with KafkaRawEventPublisher(settings.kafka_bootstrap_servers) as publisher:
        for event in events:
            await publisher.publish(event)

    consumer = AIOKafkaConsumer(
        SourceType.AWS_CLOUDTRAIL.topic_name,
        bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id=f"test-generator-{marker}",
        auto_offset_reset="earliest",
    )
    await consumer.start()
    try:
        found = {}
        async with asyncio.timeout(20):
            async for msg in consumer:
                payload = json.loads(msg.value)
                if payload["raw_payload"].get("_test_marker") == marker:
                    found[payload["raw_payload"]["seq"]] = payload
                    if len(found) == len(events):
                        break
    finally:
        await consumer.stop()

    assert len(found) == 3

    normal_msg = found[0]
    assert normal_msg["source_type"] == "aws_cloudtrail"
    assert normal_msg["_synthetic_ground_truth"]["is_malicious"] is False
    assert normal_msg["_synthetic_ground_truth"]["behavior_class"] == "normal"

    malicious_msg = found[2]
    assert malicious_msg["_synthetic_ground_truth"]["is_malicious"] is True
    assert malicious_msg["_synthetic_ground_truth"]["attack_technique"] == "T1078"

    # event_id round-trips as a valid UUID string, not mangled by JSON encoding.
    uuid.UUID(normal_msg["event_id"])
