"""Requires the live M8 infra stack (Postgres + Kafka) — belongs in
tests/integration/, not beside normalization's pure unit tests, per
docs/architecture/02-folder-structure.md §5.

Runs the *real* NormalizationPipeline (Module M17) wired to real
infrastructure: SqlAlchemy repositories against the real `raw_events`/
`normalized_events` tables (M17's Alembic migration), and real Kafka
publishers — then reads the actual topics back with an independent consumer,
proving the whole live wire-up, not just that the pure pipeline logic (see
tests/normalization/test_pipeline.py) is correct in isolation.
"""

from __future__ import annotations

import asyncio
import json
import uuid

import pytest
from aiokafka import AIOKafkaConsumer
from sqlalchemy import text

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.events.infrastructure.repository import (
    SqlAlchemyNormalizedEventRepository,
    SqlAlchemyRawEventRepository,
)
from soc_platform.normalization.application.pipeline import (
    NormalizationPipeline,
    PipelineOutcome,
)
from soc_platform.normalization.application.registry import MapperRegistry
from soc_platform.normalization.infrastructure.dlq_publisher import (
    DLQ_TOPIC,
    KafkaDlqPublisher,
)
from soc_platform.normalization.infrastructure.dns_mapper import DnsMapper
from soc_platform.normalization.infrastructure.normalized_event_publisher import (
    NORMALIZED_TOPIC,
    KafkaNormalizedEventPublisher,
)
from soc_platform.platform_core.config import get_settings
from soc_platform.platform_core.db import async_session_factory


def _dns_raw_event(marker: str, *, query_name: str | None = None) -> RawEvent:
    # dedup_key is content-derived (source_type|entity_id|action|time-bucket,
    # normalization/domain/dedup.py) — a *fixed* query_name/timestamp here
    # would make this event's dedup_key identical across separate test runs,
    # not just within one, so a second run of the suite would find a prior
    # run's row still in Postgres and legitimately dedupe against it. Folding
    # the marker into query_name keeps every test run's dedup_key unique.
    return RawEvent(
        source_type=SourceType.DNS,
        raw_payload={
            "timestamp": "2026-08-08T12:00:00+00:00",
            "client_ip": "10.0.0.5",
            "query_name": query_name or f"{marker}.example.com",
            "query_type": "A",
            "response_code": "NOERROR",
            "_test_marker": marker,
        },
        ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.NORMAL),
    )


async def _build_pipeline(session, registry: MapperRegistry) -> NormalizationPipeline:
    settings = get_settings()
    normalized_publisher = KafkaNormalizedEventPublisher(settings.kafka_bootstrap_servers)
    dlq_publisher = KafkaDlqPublisher(settings.kafka_bootstrap_servers)
    await normalized_publisher.start()
    await dlq_publisher.start()
    pipeline = NormalizationPipeline(
        mapper_registry=registry,
        raw_event_repository=SqlAlchemyRawEventRepository(session),
        normalized_event_repository=SqlAlchemyNormalizedEventRepository(session),
        normalized_event_publisher=normalized_publisher,
        dlq_publisher=dlq_publisher,
    )
    return pipeline, normalized_publisher, dlq_publisher


async def _consume_one(topic: str, marker: str, settings) -> dict:
    consumer = AIOKafkaConsumer(
        topic,
        bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id=f"test-normalization-{marker}",
        auto_offset_reset="earliest",
    )
    await consumer.start()
    try:
        async with asyncio.timeout(20):
            async for msg in consumer:
                payload = json.loads(msg.value)
                haystack = json.dumps(payload)
                if marker in haystack:
                    return payload
    finally:
        await consumer.stop()
    raise AssertionError(f"no message containing marker {marker} seen on {topic}")


@pytest.mark.asyncio
async def test_successful_event_persists_to_postgres_and_publishes_to_kafka() -> None:
    settings = get_settings()
    marker = str(uuid.uuid4())
    registry = MapperRegistry()
    registry.register(SourceType.DNS, DnsMapper())

    async with async_session_factory() as session:
        pipeline, normalized_publisher, dlq_publisher = await _build_pipeline(session, registry)
        try:
            raw_event = _dns_raw_event(marker)
            result = await pipeline.process(raw_event)
        finally:
            await normalized_publisher.stop()
            await dlq_publisher.stop()

    assert result.outcome == PipelineOutcome.NORMALIZED

    async with async_session_factory() as session:
        raw_row = await session.execute(
            text("SELECT source_type FROM raw_events WHERE id = :id"),
            {"id": str(raw_event.event_id)},
        )
        assert raw_row.scalar_one() == "dns"

        normalized_row = await session.execute(
            text("SELECT category, severity FROM normalized_events WHERE raw_event_id = :id"),
            {"id": str(raw_event.event_id)},
        )
        category, severity = normalized_row.one()
        assert category == "Network Activity"
        assert severity == "informational"

    published = await _consume_one(NORMALIZED_TOPIC, marker, settings)
    assert published["category"] == "Network Activity"
    assert published["_synthetic_ground_truth"]["is_malicious"] is False


@pytest.mark.asyncio
async def test_second_delivery_of_the_same_event_is_deduped_not_duplicated() -> None:
    marker = str(uuid.uuid4())
    registry = MapperRegistry()
    registry.register(SourceType.DNS, DnsMapper())

    # Two distinct RawEvents (distinct event_id, as two separate Kafka
    # deliveries would be) but identical entity/action/time -> identical
    # dedup_key, exactly docs/architecture/03-event-schemas.md §2's scenario.
    # Marker-scoped query_name keeps this pair's dedup_key unique to this
    # test run (see _dns_raw_event's docstring) while staying identical to
    # *each other*, which is the actual thing under test here.
    dedup_query_name = f"dedup-test.{marker}.example.com"
    first = _dns_raw_event(marker, query_name=dedup_query_name)
    second = _dns_raw_event(marker, query_name=dedup_query_name)

    async with async_session_factory() as session:
        pipeline, normalized_publisher, dlq_publisher = await _build_pipeline(session, registry)
        try:
            first_result = await pipeline.process(first)
            second_result = await pipeline.process(second)
        finally:
            await normalized_publisher.stop()
            await dlq_publisher.stop()

    assert first_result.outcome == PipelineOutcome.NORMALIZED
    assert second_result.outcome == PipelineOutcome.DEDUPED

    async with async_session_factory() as session:
        count = await session.execute(
            text("SELECT count(*) FROM normalized_events WHERE raw_event_id IN (:a, :b)"),
            {"a": str(first.event_id), "b": str(second.event_id)},
        )
        assert count.scalar_one() == 1  # only the first insert landed


@pytest.mark.asyncio
async def test_malformed_payload_is_routed_to_the_dlq_topic_not_dropped_silently() -> None:
    settings = get_settings()
    marker = str(uuid.uuid4())
    registry = MapperRegistry()
    registry.register(SourceType.DNS, DnsMapper())

    malformed = RawEvent(
        source_type=SourceType.DNS,
        # Missing "timestamp" -> DnsMapper.map() raises KeyError.
        raw_payload={"client_ip": "10.0.0.5", "_test_marker": marker},
    )

    async with async_session_factory() as session:
        pipeline, normalized_publisher, dlq_publisher = await _build_pipeline(session, registry)
        try:
            result = await pipeline.process(malformed)
        finally:
            await normalized_publisher.stop()
            await dlq_publisher.stop()

    assert result.outcome == PipelineOutcome.DLQ

    # The raw event is still persisted (M4 §3's "never requires replaying
    # Kafka" promise), even though it never produced a NormalizedEvent.
    async with async_session_factory() as session:
        raw_row = await session.execute(
            text("SELECT source_type FROM raw_events WHERE id = :id"),
            {"id": str(malformed.event_id)},
        )
        assert raw_row.scalar_one() == "dns"

    dlq_message = await _consume_one(DLQ_TOPIC, marker, settings)
    assert dlq_message["reason"].startswith("mapping raised KeyError")
    assert dlq_message["raw_event"]["source_type"] == "dns"


@pytest.mark.asyncio
async def test_list_recent_reconstructs_a_real_saved_event() -> None:
    """Module M20's `list_recent` — the read path every consumer of stored
    normalized events (the Context Engine demo, eventually agents/dashboard)
    depends on. Proves round-tripping through Postgres, not just save().
    """
    marker = str(uuid.uuid4())
    raw_event = _dns_raw_event(marker)

    async with async_session_factory() as session:
        registry = MapperRegistry()
        registry.register(SourceType.DNS, DnsMapper())
        pipeline, normalized_publisher, dlq_publisher = await _build_pipeline(session, registry)
        try:
            await pipeline.process(raw_event)
        finally:
            await normalized_publisher.stop()
            await dlq_publisher.stop()

    async with async_session_factory() as session:
        recent = await SqlAlchemyNormalizedEventRepository(session).list_recent(500)

    matches = [e for e in recent if e.raw_event_id == raw_event.event_id]
    assert len(matches) == 1
    reconstructed = matches[0]
    assert reconstructed.category == "Network Activity"
    assert reconstructed.class_name == "DNS Activity"
    assert reconstructed.actor.source_ip == "10.0.0.5"
    assert reconstructed.ground_truth is None  # never reconstructed on this read path
